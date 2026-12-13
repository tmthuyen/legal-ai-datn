"""Pipeline sinh dataset fact extraction theo 4 phase."""

from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from src.common.custom_exception import CustomException
from src.generation.fact_extraction.answer_generator import AnswerGenerator
from src.generation.fact_extraction.llm_runner import (
    FATAL_LLM_ERROR_CODES,
    LLMRunner,
)
from src.generation.fact_extraction.prompt_builder import (
    build_fact_variant_messages,
)
from src.generation.fact_extraction.rule_collector import RuleCollector
from src.generation.fact_extraction.validators import (
    validate_fact_variant_output,
)
from src.generation.fact_extraction.verification_runner import VerificationRunner
from src.reasoning.fact_extractor import FactExtractionError
from src.reasoning.rule_service import RuleService
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

logger = setup_logger("fact_extraction_pipeline", "fact_extraction_pipeline.log")


class FactExtractionPipeline:
    """Điều phối 4 phase sinh dataset."""

    def __init__(
        self,
        qa_path: Path,
        rules_path: Path,
        predicates_path: Path,
        output_dir: Path,
        runner: LLMRunner | None = None,
        fact_max_retries: int = 2,
        answer_max_retries: int = 2,
        retry_on_grounding: bool = True,
    ) -> None:
        """Khởi tạo pipeline.

        Args:
            qa_path: Đường dẫn QA JSONL.
            rules_path: Đường dẫn rules set.
            predicates_path: Đường dẫn predicate catalog.
            output_dir: Thư mục output.
            runner: LLM runner; mặc định tạo mới.
            fact_max_retries: Số lần retry tối đa cho call fact.
            answer_max_retries: Số lần retry tối đa cho call answer.
            retry_on_grounding: Có retry khi evidence grounding thất bại.
        """
        self.output_dir = output_dir
        self.collector = RuleCollector(
            qa_path=qa_path,
            rules_path=rules_path,
            predicates_path=predicates_path,
        )
        self._runner = runner
        self._answer_generator: AnswerGenerator | None = None
        self.fact_max_attempts = max(1, fact_max_retries + 1)
        self.answer_max_attempts = max(1, answer_max_retries + 1)
        self.fact_max_retries = max(0, fact_max_retries)
        self.answer_max_retries = max(0, answer_max_retries)
        self.retry_on_grounding = retry_on_grounding
        self.rule_service = RuleService()
        self.verification_runner = VerificationRunner(rule_service=self.rule_service)
        self.phase_stats: dict[str, dict[str, int]] = {
            "phase1": self._empty_stats(),
            "phase2": self._empty_stats(),
            "phase3": self._empty_stats(),
            "phase4": self._empty_stats(),
        }
        self.article_stats: dict[str, dict[str, int]] = defaultdict(
            self._empty_article_stats
        )

    @staticmethod
    def _empty_stats() -> dict[str, int]:
        """Tạo bộ đếm stats cho một phase.

        Returns:
            dict[str, int]: Bộ đếm rỗng.
        """
        return {
            "rows_total": 0,
            "rows_done": 0,
            "rows_failed": 0,
            "calls": 0,
            "accepted": 0,
            "rejected": 0,
            "retries": 0,
            "grounding_dropped": 0,
            "variants_dropped": 0,
        }

    @staticmethod
    def _empty_article_stats() -> dict[str, int]:
        """Tạo bộ đếm stats cho một Article.

        Returns:
            dict[str, int]: Bộ đếm rỗng.
        """
        return {
            "fact_calls": 0,
            "fact_accepted": 0,
            "fact_rejected": 0,
            "fact_retries": 0,
            "answer_calls": 0,
            "answer_accepted": 0,
            "answer_rejected": 0,
            "answer_retries": 0,
            "grounding_dropped": 0,
        }

    def _record_progress(
        self,
        phase: str,
        article_id: str,
        event: dict[str, Any],
    ) -> None:
        """Ghi nhận một attempt call vào stats và log.

        Args:
            phase: Phase hiện tại.
            article_id: Article đang chạy.
            event: Sự kiện từ LLMRunner.
        """
        stats = self.phase_stats[phase]
        article = self.article_stats[article_id]
        call_type = str(event.get("call_type"))
        status = str(event.get("status"))
        is_retry = bool(event.get("is_retry"))
        attempt = event.get("attempt")
        max_attempts = event.get("max_attempts")
        stats["calls"] += 1
        if status == "accepted":
            stats["accepted"] += 1
        else:
            stats["rejected"] += 1
        if is_retry:
            stats["retries"] += 1

        prefix = "FACT" if call_type == "fact" else "ANSWER"
        if call_type == "fact":
            article["fact_calls"] += 1
            if status == "accepted":
                article["fact_accepted"] += 1
            else:
                article["fact_rejected"] += 1
            if is_retry:
                article["fact_retries"] += 1
        else:
            article["answer_calls"] += 1
            if status == "accepted":
                article["answer_accepted"] += 1
            else:
                article["answer_rejected"] += 1
            if is_retry:
                article["answer_retries"] += 1

        error_text = "; ".join(event.get("errors", []))
        logger.info(
            "[%s][%s] attempt %s/%s | %s%s",
            prefix,
            article_id,
            attempt,
            max_attempts,
            status.upper(),
            f" | {error_text}" if error_text else "",
        )

    def _progress_callback(
        self,
        phase: str,
        article_id: str,
    ) -> Callable[[dict[str, Any]], None]:
        """Tạo callback ghi progress cho một Article.

        Args:
            phase: Phase hiện tại.
            article_id: Article đang chạy.

        Returns:
            Callable[[dict[str, Any]], None]: Callback cho LLMRunner.
        """

        def callback(event: dict[str, Any]) -> None:
            self._record_progress(
                phase=phase,
                article_id=article_id,
                event=event,
            )

        return callback

    def _save_progress(self) -> Path:
        """Ghi stats tiến trình ra reports/progress.json.

        Returns:
            Path: Đường dẫn file progress.
        """
        payload = {
            "phase_stats": self.phase_stats,
            "article_stats": dict(self.article_stats),
        }
        return FileUtil.save_json_object(
            data=payload,
            dir=self.output_dir / "reports",
            file_name="progress.json",
        )

    def _stop_on_fatal(
        self,
        error: CustomException,
        phase: str,
        article_id: str,
        row_id: str,
    ) -> None:
        """Ghi lỗi fatal và dừng pipeline.

        Args:
            error: Lỗi fatal từ LLM.
            phase: Phase đang chạy.
            article_id: Article đang chạy.
            row_id: Row đang chạy.

        Raises:
            CustomException: Luôn raise lại lỗi fatal.
        """
        payload = {
            "status": "stopped",
            "phase": phase,
            "article_id": article_id,
            "row_id": row_id,
            "error_code": error.error_code,
            "message": error.message,
        }
        FileUtil.save_json_object(
            data=payload,
            dir=self.output_dir / "reports",
            file_name="fatal_error.json",
        )
        self._save_progress()
        logger.error(
            "[FATAL][%s] %s | article=%s | row=%s",
            error.error_code,
            error.message,
            article_id,
            row_id,
        )
        raise error

    def _write_planned_calls(self, rows: list[dict[str, Any]]) -> Path:
        """Ghi số call tối thiểu/tối đa dự kiến theo Article.

        Args:
            rows: Toàn bộ row base.

        Returns:
            Path: Đường dẫn file planned_calls.json.
        """
        scenario_counts = Counter(
            row.get("article_id") for row in rows if row.get("qa_type") == "scenario"
        )
        eligible_counts = Counter(
            row.get("article_id")
            for row in rows
            if row.get("qa_type") == "scenario" and row["rules"]["rule_ids"]
        )
        payload: dict[str, Any] = {}
        for article_id, scenario_count in sorted(scenario_counts.items()):
            answer_count = eligible_counts.get(article_id, 0)
            payload[str(article_id)] = {
                "scenario_rows": scenario_count,
                "fact_calls_min": scenario_count,
                "fact_calls_max": scenario_count * self.fact_max_attempts,
                "answer_calls_min": answer_count,
                "answer_calls_max": answer_count * self.answer_max_attempts,
                "total_calls_min": scenario_count + answer_count,
                "total_calls_max": (
                    scenario_count * self.fact_max_attempts
                    + answer_count * self.answer_max_attempts
                ),
            }
        return FileUtil.save_json_object(
            data=payload,
            dir=self.output_dir / "reports",
            file_name="planned_calls.json",
        )

    def _get_runner(self) -> LLMRunner:
        """Lấy LLM runner cho call fact, khởi tạo khi cần.

        Returns:
            LLMRunner: Runner dùng cho call fact.
        """
        if self._runner is None:
            self._runner = LLMRunner(
                call_log_path=self.output_dir / "fact_extraction_calls.json"
            )
        return self._runner

    def _get_answer_generator(self) -> AnswerGenerator:
        """Lấy AnswerGenerator, khởi tạo khi cần.

        Returns:
            AnswerGenerator: Generator dùng cho call answer.
        """
        if self._answer_generator is None:
            answer_runner = LLMRunner(
                call_log_path=self.output_dir / "answer_with_verification_calls.json"
            )
            self._answer_generator = AnswerGenerator(runner=answer_runner)
        return self._answer_generator

    def run_phase1(
        self,
        article_ids: list[str] | None = None,
        max_rows: int | None = None,
    ) -> list[dict[str, Any]]:
        """Chạy phase 1: collect rules và chuẩn hoá row.

        Args:
            article_ids: Article cần lấy; rỗng lấy tất cả.
            max_rows: Giới hạn số scenario.

        Returns:
            list[dict[str, Any]]: Toàn bộ row base.
        """
        rows = self.collector.load_base_rows(
            article_ids=article_ids,
            max_rows=max_rows,
        )
        FileUtil.save_jsonl_file(
            data=rows,
            dir=self.output_dir,
            file_name="step1_all_rows_base.jsonl",
        )
        self.phase_stats["phase1"]["rows_total"] = len(rows)
        self.phase_stats["phase1"]["rows_done"] = len(rows)
        self._write_planned_calls(rows=rows)
        self._save_progress()
        logger.info("Phase 1 xong: %s rows.", len(rows))
        return rows

    def run_phase2(
        self,
        n_variants: int = 10,
        force: bool = False,
    ) -> list[dict[str, Any]]:
        """Chạy phase 2: trích facts và sinh biến thể.

        Args:
            n_variants: Số biến thể mỗi row.
            force: Chạy lại cả row đã có.

        Returns:
            list[dict[str, Any]]: Danh sách item variants.json.
        """
        rows = FileUtil.load_jsonl_file(
            file_path=self.output_dir / "step1_all_rows_base.jsonl"
        )
        items: list[dict[str, Any]] = []
        variants_path = self.output_dir / "variants.json"
        if variants_path.exists() and not force:
            loaded = FileUtil.load_json_file(file_path=variants_path)
            if isinstance(loaded, list):
                items = loaded
        existing_ids = {str(item.get("source_id")) for item in items}

        scenario_rows = [row for row in rows if row.get("qa_type") == "scenario"]
        pending_rows = [
            row
            for row in scenario_rows
            if str(row.get("source_id")) not in existing_ids
        ]
        total_by_article = Counter(str(row.get("article_id")) for row in pending_rows)
        index_by_article: dict[str, int] = defaultdict(int)
        self.phase_stats["phase2"]["rows_total"] = len(pending_rows)

        for row in pending_rows:
            article_id = str(row.get("article_id"))
            index_by_article[article_id] += 1
            row_number = index_by_article[article_id]
            logger.info(
                "[FACT][%s] row %s/%s start | source_id=%s",
                article_id,
                row_number,
                total_by_article[article_id],
                row["source_id"],
            )
            if not row["rules"]["rule_bundle"]:
                logger.warning("Bỏ qua row không có rule: %s", row["row_id"])
                self.phase_stats["phase2"]["rows_failed"] += 1
                continue

            messages = build_fact_variant_messages(
                row=row,
                fact_extractor=self.collector.fact_extractor,
                n_variants=n_variants,
            )
            accepted_holder: dict[str, Any] = {}

            def _validate(
                parsed: dict[str, Any], current_row: dict[str, Any]
            ) -> list[str]:
                try:
                    accepted_holder["normalized"] = validate_fact_variant_output(
                        parsed=parsed,
                        row=current_row,
                        fact_extractor=self.collector.fact_extractor,
                        n_variants=n_variants,
                        retry_on_grounding=self.retry_on_grounding,
                    )
                    return []
                except FactExtractionError as error:
                    return [str(error)]

            try:
                self._get_runner().run_json(
                    call_type="fact",
                    source_id=row["source_id"],
                    row_id=row["row_id"],
                    messages=messages,
                    validator=lambda output, r=row: _validate(output, r),
                    max_attempts=self.fact_max_attempts,
                    prompt_version="fact_extraction_v1",
                    progress_callback=self._progress_callback(
                        phase="phase2",
                        article_id=article_id,
                    ),
                )
                normalized = accepted_holder["normalized"]
            except CustomException as error:
                if error.error_code in FATAL_LLM_ERROR_CODES:
                    self._stop_on_fatal(
                        error=error,
                        phase="phase2",
                        article_id=article_id,
                        row_id=row["row_id"],
                    )
                logger.error("Bỏ qua %s do lỗi: %s", row["row_id"], error)
                self.phase_stats["phase2"]["rows_failed"] += 1
                continue
            except Exception as error:
                logger.error("Bỏ qua %s do lỗi: %s", row["row_id"], error)
                self.phase_stats["phase2"]["rows_failed"] += 1
                continue

            dropped_count = len(normalized["original"].get("grounding_dropped", []))
            normalized_variants: list[dict[str, Any]] = []
            for variant in normalized["variants"]:
                dropped_count += len(variant.get("grounding_dropped", []))
                normalized_variants.append(
                    {
                        key: value
                        for key, value in variant.items()
                        if key != "grounding_dropped"
                    }
                )
            variants_dropped = len(normalized.get("dropped_variants", []))
            self.phase_stats["phase2"]["grounding_dropped"] += dropped_count
            self.phase_stats["phase2"]["variants_dropped"] += variants_dropped
            self.article_stats[article_id]["grounding_dropped"] += dropped_count

            item = deepcopy(row)
            item["facts"] = {
                key: value
                for key, value in normalized["original"].items()
                if key != "grounding_dropped"
            }
            item["variants"] = normalized_variants
            items.append(item)
            existing_ids.add(row["source_id"])
            self.phase_stats["phase2"]["rows_done"] += 1

            FileUtil.save_json_file(
                data=items,
                dir=self.output_dir,
                file_name="variants.json",
            )
            logger.info(
                "[FACT][%s] row %s/%s done | variants=%s | "
                "variants_dropped=%s | grounding_dropped=%s",
                article_id,
                row_number,
                total_by_article[article_id],
                len(normalized_variants),
                variants_dropped,
                dropped_count,
            )

        self._save_progress()
        logger.info("Phase 2 xong: %s items.", len(items))
        return items

    def run_phase3(self, force: bool = False) -> list[dict[str, Any]]:
        """Chạy phase 3: verify row gốc.

        Args:
            force: Chạy lại dù đã có output.

        Returns:
            list[dict[str, Any]]: Scenario originals đã verify.
        """
        path = self.output_dir / "step3_verification.jsonl"
        if path.exists() and not force:
            rows = FileUtil.load_jsonl_file(file_path=path)
            self.phase_stats["phase3"]["rows_total"] = len(rows)
            self.phase_stats["phase3"]["rows_done"] = len(rows)
            self._save_progress()
            return rows

        items = FileUtil.load_json_file(file_path=self.output_dir / "variants.json")
        self.phase_stats["phase3"]["rows_total"] = len(items)
        verified_rows: list[dict[str, Any]] = []
        for index, item in enumerate(items, start=1):
            row = {key: value for key, value in item.items() if key != "variants"}
            logger.info(
                "[VERIFY][%s] row %s/%s start",
                row.get("article_id"),
                index,
                len(items),
            )
            row["verification"] = self.verification_runner.verify_row(row=row)
            item["verification"] = deepcopy(row["verification"])
            verified_rows.append(row)
            self.phase_stats["phase3"]["rows_done"] += 1

        FileUtil.save_jsonl_file(
            data=verified_rows,
            dir=self.output_dir,
            file_name="step3_verification.jsonl",
        )
        FileUtil.save_json_file(
            data=items,
            dir=self.output_dir,
            file_name="variants.json",
        )
        self._save_progress()
        logger.info("Phase 3 xong: %s rows.", len(verified_rows))
        return verified_rows

    def run_phase4(self, force: bool = False) -> list[dict[str, Any]]:
        """Chạy phase 4: sinh answer và merge dataset cuối.

        Args:
            force: Chạy lại dù đã có output.

        Returns:
            list[dict[str, Any]]: Dataset cuối all_rows.
        """
        output_path = self.output_dir / "all_rows.jsonl"
        if output_path.exists() and not force:
            rows = FileUtil.load_jsonl_file(file_path=output_path)
            self.phase_stats["phase4"]["rows_total"] = sum(
                1 for row in rows if row["qa_type"] == "scenario"
            )
            self.phase_stats["phase4"]["rows_done"] = self.phase_stats["phase4"][
                "rows_total"
            ]
            self._save_progress()
            return rows

        base_rows = FileUtil.load_jsonl_file(
            file_path=self.output_dir / "step1_all_rows_base.jsonl"
        )
        content_rows = [row for row in base_rows if row.get("qa_type") == "content"]
        verified_rows = FileUtil.load_jsonl_file(
            file_path=self.output_dir / "step3_verification.jsonl"
        )

        eligible_rows = [
            row
            for row in verified_rows
            if row["rules"]["rule_ids"] and row["verification"]["results"]
        ]
        total_by_article = Counter(str(row.get("article_id")) for row in eligible_rows)
        index_by_article: dict[str, int] = defaultdict(int)
        self.phase_stats["phase4"]["rows_total"] = len(eligible_rows)

        answer_generator: AnswerGenerator | None = None
        for row in verified_rows:
            article_id = str(row.get("article_id"))
            if not row["rules"]["rule_ids"] or not row["verification"]["results"]:
                row["answers"]["with_verification"] = None
                continue
            index_by_article[article_id] += 1
            row_number = index_by_article[article_id]
            logger.info(
                "[ANSWER][%s] row %s/%s start | source_id=%s",
                article_id,
                row_number,
                total_by_article[article_id],
                row["source_id"],
            )
            if answer_generator is None:
                answer_generator = self._get_answer_generator()
            try:
                answer = answer_generator.generate(
                    row=row,
                    max_attempts=self.answer_max_attempts,
                    progress_callback=self._progress_callback(
                        phase="phase4",
                        article_id=article_id,
                    ),
                )
                self.phase_stats["phase4"]["rows_done"] += 1
                logger.info(
                    "[ANSWER][%s] row %s/%s done",
                    article_id,
                    row_number,
                    total_by_article[article_id],
                )
            except CustomException as error:
                if error.error_code in FATAL_LLM_ERROR_CODES:
                    self._stop_on_fatal(
                        error=error,
                        phase="phase4",
                        article_id=article_id,
                        row_id=row["row_id"],
                    )
                logger.error("Sinh answer lỗi cho %s: %s", row["row_id"], error)
                answer = None
                self.phase_stats["phase4"]["rows_failed"] += 1
            except Exception as error:
                logger.error("Sinh answer lỗi cho %s: %s", row["row_id"], error)
                answer = None
                self.phase_stats["phase4"]["rows_failed"] += 1
            row["answers"]["with_verification"] = answer

        all_rows = content_rows + verified_rows
        FileUtil.save_jsonl_file(
            data=all_rows,
            dir=self.output_dir,
            file_name="all_rows.jsonl",
        )

        items = FileUtil.load_json_file(file_path=self.output_dir / "variants.json")
        row_map = {row["source_id"]: row for row in verified_rows}
        for item in items:
            source_id = str(item.get("source_id"))
            if source_id in row_map:
                variants = item.get("variants", [])
                item.clear()
                item.update(deepcopy(row_map[source_id]))
                item["variants"] = variants
        FileUtil.save_json_file(
            data=items,
            dir=self.output_dir,
            file_name="variants.json",
        )
        self._save_progress()

        logger.info(
            "Phase 4 xong: %s content + %s scenario.",
            len(content_rows),
            len(verified_rows),
        )
        return all_rows

    def write_report(self, rows: list[dict[str, Any]]) -> Path:
        """Ghi report thống kê cơ bản.

        Args:
            rows: Dataset cuối.

        Returns:
            Path: Đường dẫn report.
        """
        summary = {
            "total": len(rows),
            "content": sum(1 for row in rows if row["qa_type"] == "content"),
            "scenario": sum(1 for row in rows if row["qa_type"] == "scenario"),
            "with_verification": sum(
                1 for row in rows if row["answers"].get("with_verification") is not None
            ),
            "retry_config": {
                "fact_max_retries": self.fact_max_retries,
                "answer_max_retries": self.answer_max_retries,
                "fact_max_attempts": self.fact_max_attempts,
                "answer_max_attempts": self.answer_max_attempts,
                "retry_on_grounding": self.retry_on_grounding,
            },
            "phase_stats": self.phase_stats,
            "article_stats": dict(self.article_stats),
        }
        path = FileUtil.save_json_object(
            data=summary,
            dir=self.output_dir / "reports",
            file_name="run_summary.json",
        )
        return path
