"""Điều phối sinh QA thường V2 từ selected article context.

Service này gọi LLM theo từng Article, hậu xử lý no-drop, validate
deterministic, lưu raw response/failed item và hỗ trợ checkpoint/resume theo
trạng thái ``ok | warning | failed``.
"""

import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.citation_utils import extract_citation_ids
from src.generation.llm_client import (
    BaseLLMClient,
    _extract_retry_delay_seconds,
    create_llm_client,
)
from src.generation.qa_v2.context_adapter import (
    ArticleContextBundle,
    ContextAdapter,
)
from src.generation.qa_v2.models import (
    ArticleCheckpoint,
    CheckpointDocument,
    CheckpointStatus,
    DatasetManifestV2,
    ItemStatus,
    ManifestCountsV2,
    ManifestGenerator,
    ManifestResume,
    QAItemV2,
    RawGenerationResponse,
    RawQAItemV2,
    StatusReason,
    StatusReasonLevel,
)
from src.generation.qa_v2.post_processor import post_process_item
from src.generation.qa_v2.prompt_builder import (
    PROMPT_VERSION,
    build_prompt_snapshot,
    build_system_prompt,
    build_user_prompt,
)
from src.generation.qa_v2.validator import validate_rows
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(name="qa_v2_service", filename="qa_v2_service.log")

SCENARIO_FILE = "scenario_qa.jsonl"
MANIFEST_FILE = "manifest.json"
REPORT_FILE = "generation_report.json"
CHECKPOINT_FILE = "checkpoint.json"
FAILED_ITEMS_FILE = "failed_items.jsonl"
RAW_RESPONSES_DIR = "raw_responses"
PROMPTS_DIR = "prompts"

_QA_ID_PATTERN = re.compile(r"^QA_SCENARIO_V2_(\d+)$")
_FATAL_ERROR_CODES = {
    "LLM_QUOTA_EXHAUSTED",
    "LLM_AUTH_FAILED",
    "LLM_PERMISSION_DENIED",
    "LLM_MODEL_NOT_FOUND",
    "MISSING_GEMINI_API_KEY",
    "MISSING_OPENAI_API_KEY",
    "MISSING_GOOGLE_GENAI",
    "MISSING_OPENAI_SDK",
    "UNSUPPORTED_LLM_PROVIDER",
}
_RETRY_WAIT_SCHEDULE_SECONDS = (5.0, 15.0, 30.0)
_RATE_LIMIT_MAX_WAIT_SECONDS = 90.0
_MIN_REQUEST_INTERVAL_SECONDS = 5.0


def run_generation_v2(
    context_file: Path,
    output_dir: Path,
    article_ids: Optional[list[str]] = None,
    pilot_articles: Optional[int] = None,
    generate_all: bool = False,
    resume: bool = True,
    max_retries: int = 3,
    dry_run: bool = False,
    enable_judge: bool = False,
) -> dict[str, object]:
    """Chạy sinh QA V2 theo tham số CLI.

    Args:
        context_file: Đường dẫn selected article context.
        output_dir: Thư mục output dạng ``.../generated_<run_name>``.
        article_ids: Danh sách Article cần sinh.
        pilot_articles: Số Article chọn cho pilot.
        generate_all: Chạy toàn bộ Article trong context.
        resume: Có resume từ checkpoint hay không.
        max_retries: Số lần thử tối đa mỗi Article.
        dry_run: Chỉ trả về danh sách Article/candidate, không gọi LLM.
        enable_judge: Cờ judge tùy chọn (chưa chạy trong validator).

    Returns:
        dict[str, object]: Tóm tắt kết quả chạy.
    """
    settings = get_settings()
    service = QAGenerationV2Service(
        context_file=context_file,
        output_dir=output_dir,
        settings=settings,
    )
    return service.run(
        article_ids=article_ids,
        pilot_articles=pilot_articles,
        generate_all=generate_all,
        resume=resume,
        max_retries=max_retries,
        dry_run=dry_run,
        enable_judge=enable_judge,
    )


class QAGenerationV2Service:
    """Service sinh QA scenario V2 có checkpoint/resume."""

    def __init__(
        self,
        context_file: Path,
        output_dir: Path,
        settings: Optional[Settings] = None,
    ) -> None:
        """Khởi tạo service và adapter context.

        Args:
            context_file: Đường dẫn selected article context.
            output_dir: Thư mục output của lần sinh.
            settings: Cấu hình hệ thống; nếu None dùng get_settings().
        """
        self.context_file = context_file
        self.output_dir = output_dir
        self.settings = settings or get_settings()
        self.adapter = ContextAdapter(context_path=context_file)
        self._llm_client: Optional[BaseLLMClient] = None

    def run(
        self,
        article_ids: Optional[list[str]] = None,
        pilot_articles: Optional[int] = None,
        generate_all: bool = False,
        resume: bool = True,
        max_retries: int = 3,
        dry_run: bool = False,
        enable_judge: bool = False,
    ) -> dict[str, object]:
        """Thực thi một lượt sinh QA V2.

        Args:
            article_ids: Danh sách Article cần sinh.
            pilot_articles: Số Article chọn cho pilot.
            generate_all: Chạy toàn bộ Article.
            resume: Có resume từ checkpoint hay không.
            max_retries: Số lần thử tối đa mỗi Article.
            dry_run: Chỉ xem danh sách Article/candidate.
            enable_judge: Cờ judge tùy chọn.

        Returns:
            dict[str, object]: Tóm tắt kết quả.
        """
        if max_retries < 1:
            raise CustomException(
                message="--max-retries phải >= 1.",
                status_code=400,
                error_code="INVALID_MAX_RETRIES",
            )
        selected_articles = self._select_articles(
            article_ids=article_ids,
            pilot_articles=pilot_articles,
            generate_all=generate_all,
        )
        if dry_run:
            return self._build_dry_run_result(selected_articles=selected_articles)

        self._validate_output_dir()
        selected_ids = [
            str(article.get("article_id", "")) for article in selected_articles
        ]
        checkpoint = self._load_or_create_checkpoint(resume=resume)
        for article_id in selected_ids:
            checkpoint.articles.setdefault(article_id, ArticleCheckpoint())
        self._save_prompt_snapshot()
        self._save_checkpoint(checkpoint=checkpoint)

        rows = self._load_existing_rows(resume=resume)
        failed_items = self._load_existing_failed_items(resume=resume)
        existing_questions = {
            _normalize_question(str(row.get("question", ""))) for row in rows
        }
        next_seq = self._next_sequence(rows=rows)

        start_time = time.perf_counter()
        skipped_ok = 0
        skipped_warning = 0
        processed_count = 0
        rows_this_run = 0
        row_status_counts_this_run = {"ok": 0, "warning": 0, "failed": 0}
        failed_items_this_run = 0
        failed_by_reason: dict[str, int] = {}
        failed_article_ids: list[str] = []
        soft_target_stats: dict[str, int] = {}
        stop_early = False
        stop_reason: Optional[str] = None

        for loop_index, article in enumerate(selected_articles, start=1):
            article_id = str(article.get("article_id", ""))
            state = checkpoint.articles[article_id]
            if state.status == CheckpointStatus.OK:
                skipped_ok += 1
                print(
                    f"[{loop_index}/{len(selected_articles)}] Bỏ qua {article_id}: ok",
                    flush=True,
                )
                LOGGER.info("Bỏ qua %s vì checkpoint đã ok.", article_id)
                continue
            if (
                state.status == CheckpointStatus.WARNING
                and not _is_all_failed_checkpoint(state=state)
            ):
                skipped_warning += 1
                print(
                    f"[{loop_index}/{len(selected_articles)}] Bỏ qua {article_id}: warning",
                    flush=True,
                )
                LOGGER.info("Bỏ qua %s vì checkpoint đã warning.", article_id)
                continue
            if state.status == CheckpointStatus.WARNING:
                LOGGER.info(
                    "Chạy lại %s vì toàn bộ row hoặc group đều failed.",
                    article_id,
                )

            processed_count += 1
            bundle = self.adapter.build_bundle(article=article)
            state.status = CheckpointStatus.RUNNING
            state.last_error = None
            state.retry_count = 0
            state.generated_items = 0
            self._save_checkpoint(checkpoint=checkpoint)
            print(
                f"[{loop_index}/{len(selected_articles)}] {article_id}: bắt đầu sinh...",
                flush=True,
            )

            response, fatal_message, last_error, success_attempt = (
                self._call_llm_with_retries(
                    bundle=bundle,
                    article=article,
                    state=state,
                    max_retries=max_retries,
                    checkpoint=checkpoint,
                )
            )
            if response is None:
                state.status = CheckpointStatus.FAILED
                state.last_error = fatal_message or last_error or "LLM call thất bại."
                failed_article_ids.append(article_id)
                self._save_checkpoint(checkpoint=checkpoint)
                print(
                    f"[{loop_index}/{len(selected_articles)}] {article_id}: failed "
                    f"({state.last_error})",
                    flush=True,
                )
                if fatal_message is not None:
                    stop_early = True
                    stop_reason = fatal_message
                    LOGGER.error("Dừng run do lỗi không thể retry: %s", fatal_message)
                    break
                continue

            article_rows, article_failures, report = self._process_response(
                response=response,
                bundle=bundle,
                article=article,
                start_seq=next_seq,
                attempt=success_attempt or max(state.attempt, 1),
            )
            failed_items.extend(article_failures)
            failed_items_this_run += len(article_failures)
            for failure in article_failures:
                code = str(failure.get("reason_code", "UNKNOWN"))
                failed_by_reason[code] = failed_by_reason.get(code, 0) + 1
            self._update_soft_target_stats(
                report=report,
                article_id=article_id,
                soft_target_stats=soft_target_stats,
            )

            accepted_rows: list[QAItemV2] = []
            for row in article_rows:
                normalized_question = _normalize_question(row.question)
                if normalized_question in existing_questions:
                    duplicate_failure = {
                        "article_id": article_id,
                        "item_index": None,
                        "attempt": row.attempt,
                        "status": "failed",
                        "reason_code": "DUPLICATE_QUESTION",
                        "reason": "question trùng normalized question đã có",
                        "raw_item": row.model_dump(mode="json"),
                    }
                    article_failures.append(duplicate_failure)
                    failed_items.append(duplicate_failure)
                    failed_items_this_run += 1
                    failed_by_reason["DUPLICATE_QUESTION"] = (
                        failed_by_reason.get("DUPLICATE_QUESTION", 0) + 1
                    )
                    continue
                existing_questions.add(normalized_question)
                final_id = f"QA_SCENARIO_V2_{next_seq:06d}"
                next_seq += 1
                accepted_rows.append(row.model_copy(update={"id": final_id}))
                rows.append(
                    row.model_copy(update={"id": final_id}).model_dump(mode="json")
                )

            if not accepted_rows:
                state.status = CheckpointStatus.FAILED
                state.last_error = "Không có row mới dựng được sau hậu kiểm/validator."
                state.generated_items = 0
                failed_article_ids.append(article_id)
            else:
                rows_this_run += len(accepted_rows)
                for row in accepted_rows:
                    row_status_counts_this_run[row.status.value] = (
                        row_status_counts_this_run.get(row.status.value, 0) + 1
                    )
                has_non_ok = any(row.status != ItemStatus.OK for row in accepted_rows)
                state.generated_items = len(accepted_rows)
                state.status_counts = _count_row_statuses(accepted_rows)
                state.group_status = _extract_group_statuses(
                    report=report,
                    article_id=article_id,
                )
                all_rows_failed = all(
                    row.status == ItemStatus.FAILED for row in accepted_rows
                )
                all_groups_failed = bool(state.group_status) and all(
                    status_value == ItemStatus.FAILED.value
                    for status_value in state.group_status.values()
                )
                if all_rows_failed or all_groups_failed:
                    state.status = CheckpointStatus.FAILED
                    state.last_error = "Toàn bộ row hoặc group đều failed."
                    failed_article_ids.append(article_id)
                else:
                    state.status = (
                        CheckpointStatus.WARNING if has_non_ok else CheckpointStatus.OK
                    )
                    state.last_error = None
                state.retry_count = 0

            self._save_rows(rows=rows)
            self._save_failed_items(failed_items=failed_items)
            self._save_checkpoint(checkpoint=checkpoint)
            LOGGER.info(
                "%s: %s row mới, %s item lỗi, trạng thái=%s.",
                article_id,
                len(accepted_rows),
                len(article_failures),
                state.status.value,
            )
            print(
                f"[{loop_index}/{len(selected_articles)}] {article_id}: "
                f"status={state.status.value}, rows={len(accepted_rows)}, "
                f"failures={len(article_failures)}",
                flush=True,
            )

        elapsed_seconds = time.perf_counter() - start_time
        self._save_rows(rows=rows)
        self._save_failed_items(failed_items=failed_items)
        self._save_checkpoint(checkpoint=checkpoint)
        report = self._build_generation_report(
            selected_ids=selected_ids,
            checkpoint=checkpoint,
            rows=rows,
            processed_count=processed_count,
            skipped_ok=skipped_ok,
            skipped_warning=skipped_warning,
            failed_article_ids=failed_article_ids,
            rows_this_run=rows_this_run,
            row_status_counts_this_run=row_status_counts_this_run,
            failed_items_this_run=failed_items_this_run,
            failed_by_reason=failed_by_reason,
            soft_target_stats=soft_target_stats,
            elapsed_seconds=elapsed_seconds,
            stop_early=stop_early,
            stop_reason=stop_reason,
            enable_judge=enable_judge,
        )
        self._save_report(report=report)
        failed_article_count = sum(
            1
            for article_id in selected_ids
            if checkpoint.articles[article_id].status == CheckpointStatus.FAILED
        )
        manifest = self._build_manifest(
            rows=rows,
            skipped_ok=skipped_ok,
            skipped_warning=skipped_warning,
            processed_count=processed_count,
            failed_articles=failed_article_count,
        )
        self._save_manifest(manifest=manifest)
        return {
            "output_dir": str(self.output_dir),
            "status": report["status"],
            "selected_articles": len(selected_ids),
            "processed_articles": processed_count,
            "skipped_ok": skipped_ok,
            "skipped_warning": skipped_warning,
            "failed_articles": len(set(failed_article_ids)),
            "rows_this_run": rows_this_run,
            "row_status_counts_this_run": row_status_counts_this_run,
            "failed_items_this_run": failed_items_this_run,
            "total_rows": len(rows),
            "elapsed_seconds": round(elapsed_seconds, 3),
            "stop_reason": stop_reason,
        }

    def _select_articles(
        self,
        article_ids: Optional[list[str]],
        pilot_articles: Optional[int],
        generate_all: bool,
    ) -> list[dict[str, object]]:
        """Chọn danh sách Article theo tham số CLI.

        Args:
            article_ids: Danh sách Article ID được chỉ định.
            pilot_articles: Số Article pilot.
            generate_all: Chọn toàn bộ Article.

        Returns:
            list[dict[str, object]]: Danh sách Article được chọn.

        Raises:
            CustomException: Khi tham số chọn không hợp lệ.
        """
        articles = self.adapter.get_articles()
        if article_ids:
            article_map = {
                str(article.get("article_id", "")): article for article in articles
            }
            missing = [
                article_id
                for article_id in article_ids
                if article_id not in article_map
            ]
            if missing:
                raise CustomException(
                    message=f"article_id không tồn tại trong context: {missing}",
                    status_code=404,
                    error_code="ARTICLE_NOT_FOUND",
                )
            return [article_map[article_id] for article_id in article_ids]
        if pilot_articles is not None:
            if pilot_articles < 1:
                raise CustomException(
                    message="--pilot-articles phải >= 1.",
                    status_code=400,
                    error_code="INVALID_PILOT_COUNT",
                )
            return self._select_diverse_articles(
                articles=articles,
                count=pilot_articles,
            )
        if generate_all:
            return list(articles)
        raise CustomException(
            message="Cần chỉ định --article-ids, --pilot-articles hoặc --all.",
            status_code=400,
            error_code="MISSING_SELECTION_MODE",
        )

    def _select_diverse_articles(
        self,
        articles: list[dict[str, object]],
        count: int,
    ) -> list[dict[str, object]]:
        """Chọn pilot Article có đa dạng đặc điểm context.

        Args:
            articles: Danh sách Article gốc.
            count: Số Article cần chọn.

        Returns:
            list[dict[str, object]]: Danh sách Article được chọn.
        """
        selected: list[dict[str, object]] = []
        selected_ids: set[str] = set()

        def add_first(predicate) -> None:
            """Thêm Article đầu tiên thỏa điều kiện nếu chưa được chọn.

            Args:
                predicate: Hàm kiểm tra Article.
            """
            if len(selected) >= count:
                return
            for article in articles:
                article_id = str(article.get("article_id", ""))
                if article_id in selected_ids or not predicate(article):
                    continue
                selected.append(article)
                selected_ids.add(article_id)
                return

        add_first(lambda article: bool(article.get("exception_context")))
        add_first(lambda article: bool(article.get("reference_context")))
        add_first(lambda article: bool(article.get("related_rules")))
        for article in articles:
            if len(selected) >= count:
                break
            article_id = str(article.get("article_id", ""))
            if article_id in selected_ids:
                continue
            selected.append(article)
            selected_ids.add(article_id)
        return selected

    def _build_dry_run_result(
        self,
        selected_articles: list[dict[str, object]],
    ) -> dict[str, object]:
        """Tạo kết quả dry-run gồm Article và candidate.

        Args:
            selected_articles: Danh sách Article được chọn.

        Returns:
            dict[str, object]: Tóm tắt dry-run.
        """
        summaries: list[dict[str, object]] = []
        total_candidates = 0
        for article in selected_articles:
            bundle = self.adapter.build_bundle(article=article)
            total_candidates += len(bundle.candidates)
            summaries.append(
                {
                    "article_id": bundle.article_id,
                    "candidate_count": len(bundle.candidates),
                    "has_exception_context": bool(article.get("exception_context")),
                    "has_reference_context": bool(article.get("reference_context")),
                    "related_rule_count": len(bundle.related_rules),
                    "supporting_context_count": len(bundle.supporting_context),
                }
            )
        return {
            "dry_run": True,
            "context_file": str(self.context_file),
            "output_dir": str(self.output_dir),
            "total_articles": len(selected_articles),
            "total_candidates": total_candidates,
            "selected_articles": summaries,
        }

    def _validate_output_dir(self) -> None:
        """Kiểm tra output_dir nằm trong quy ước generated_*.

        Raises:
            CustomException: Khi thư mục output không đúng quy ước.
        """
        if not self.output_dir.name.startswith("generated_"):
            raise CustomException(
                message=(
                    "output-dir phải là thư mục con dạng generated_<run_name> "
                    "dưới backend/data/datasets/qa/v2/."
                ),
                status_code=400,
                error_code="INVALID_OUTPUT_DIR",
            )

    def _load_or_create_checkpoint(self, resume: bool) -> CheckpointDocument:
        """Đọc checkpoint hoặc tạo checkpoint mới.

        Args:
            resume: Có resume hay không.

        Returns:
            CheckpointDocument: Checkpoint hiện hành.

        Raises:
            CustomException: Khi thư mục đã có dữ liệu nhưng không cho phép resume.
        """
        checkpoint_path = self.output_dir / CHECKPOINT_FILE
        existing_files = [
            path
            for path in (
                self.output_dir / SCENARIO_FILE,
                self.output_dir / FAILED_ITEMS_FILE,
                checkpoint_path,
            )
            if path.exists()
        ]
        if existing_files and not resume:
            raise CustomException(
                message=(
                    "Output dir đã có dữ liệu; không xóa khi dùng --no-resume. "
                    "Hãy chọn thư mục generated_* mới."
                ),
                status_code=409,
                error_code="OUTPUT_DIR_NOT_EMPTY",
            )
        if checkpoint_path.exists():
            data = FileUtil.load_json_file(file_path=checkpoint_path)
            if not isinstance(data, dict):
                raise CustomException(
                    message=f"Checkpoint không hợp lệ: {checkpoint_path}",
                    status_code=400,
                    error_code="INVALID_CHECKPOINT",
                )
            migrated = _migrate_checkpoint_data(data=data)
            try:
                return CheckpointDocument.model_validate(migrated)
            except ValidationError as exc:
                raise CustomException(
                    message=f"Checkpoint sai schema: {exc}",
                    status_code=400,
                    error_code="INVALID_CHECKPOINT",
                ) from exc
        scenario_path = self.output_dir / SCENARIO_FILE
        failed_path = self.output_dir / FAILED_ITEMS_FILE
        if resume and (scenario_path.exists() or failed_path.exists()):
            raise CustomException(
                message=(
                    "Có dataset/failed_items nhưng thiếu checkpoint.json; "
                    "không thể resume an toàn."
                ),
                status_code=409,
                error_code="OUTPUT_STATE_INCONSISTENT",
            )
        return CheckpointDocument(context_file=str(self.context_file))

    def _load_existing_rows(self, resume: bool) -> list[dict[str, object]]:
        """Đọc các row đã có nếu resume.

        Args:
            resume: Có resume hay không.

        Returns:
            list[dict[str, object]]: Danh sách row hiện có.
        """
        scenario_path = self.output_dir / SCENARIO_FILE
        if not resume or not scenario_path.exists():
            return []
        return FileUtil.load_jsonl_file(file_path=scenario_path)

    def _load_existing_failed_items(self, resume: bool) -> list[dict[str, object]]:
        """Đọc các failed item đã có nếu resume.

        Args:
            resume: Có resume hay không.

        Returns:
            list[dict[str, object]]: Danh sách failed item hiện có.
        """
        failed_path = self.output_dir / FAILED_ITEMS_FILE
        if not resume or not failed_path.exists():
            return []
        return FileUtil.load_jsonl_file(file_path=failed_path)

    def _next_sequence(self, rows: list[dict[str, object]]) -> int:
        """Tính số thứ tự QA tiếp theo từ các row hiện có.

        Args:
            rows: Danh sách row hiện có.

        Returns:
            int: Số thứ tự tiếp theo.
        """
        max_value = 0
        for row in rows:
            match = _QA_ID_PATTERN.match(str(row.get("id", "")))
            if match:
                max_value = max(max_value, int(match.group(1)))
        return max_value + 1

    def _save_prompt_snapshot(self) -> None:
        """Lưu snapshot prompt vào thư mục output."""
        prompts_dir = self.output_dir / PROMPTS_DIR
        for file_name, content in build_prompt_snapshot().items():
            FileUtil.save_text_file(
                content=content,
                dir=prompts_dir,
                file_name=file_name,
            )

    def _save_checkpoint(self, checkpoint: CheckpointDocument) -> None:
        """Ghi checkpoint hiện tại ra file JSON.

        Args:
            checkpoint: Dữ liệu checkpoint.
        """
        FileUtil.save_json_object(
            data=checkpoint.model_dump(mode="json"),
            dir=self.output_dir,
            file_name=CHECKPOINT_FILE,
        )

    def _save_rows(self, rows: list[dict[str, object]]) -> None:
        """Ghi toàn bộ scenario rows ra JSONL.

        Args:
            rows: Danh sách row.
        """
        FileUtil.save_jsonl_file(
            data=rows,
            dir=self.output_dir,
            file_name=SCENARIO_FILE,
        )

    def _save_failed_items(self, failed_items: list[dict[str, object]]) -> None:
        """Ghi danh sách failed items ra JSONL.

        Args:
            failed_items: Danh sách item lỗi.
        """
        FileUtil.save_jsonl_file(
            data=failed_items,
            dir=self.output_dir,
            file_name=FAILED_ITEMS_FILE,
        )

    def _save_report(self, report: dict[str, object]) -> None:
        """Ghi generation report ra JSON.

        Args:
            report: Dữ liệu report.
        """
        FileUtil.save_json_object(
            data=report,
            dir=self.output_dir,
            file_name=REPORT_FILE,
        )

    def _save_manifest(self, manifest: DatasetManifestV2) -> None:
        """Ghi manifest dataset ra JSON.

        Args:
            manifest: Manifest dataset.
        """
        FileUtil.save_json_object(
            data=manifest.model_dump(mode="json"),
            dir=self.output_dir,
            file_name=MANIFEST_FILE,
        )

    def _get_llm_client(self) -> BaseLLMClient:
        """Tạo LLM client một lần khi cần gọi API.

        Returns:
            BaseLLMClient: Client theo cấu hình.
        """
        if self._llm_client is None:
            client_settings = self.settings.model_copy(
                update={
                    "llm_max_retries": 1,
                    "llm_min_request_interval_seconds": max(
                        self.settings.llm_min_request_interval_seconds,
                        _MIN_REQUEST_INTERVAL_SECONDS,
                    ),
                }
            )
            self._llm_client = create_llm_client(settings=client_settings)
        return self._llm_client

    def _call_llm_with_retries(
        self,
        bundle: ArticleContextBundle,
        article: dict[str, object],
        state: ArticleCheckpoint,
        max_retries: int,
        checkpoint: CheckpointDocument,
    ) -> tuple[
        Optional[RawGenerationResponse],
        Optional[str],
        Optional[str],
        Optional[int],
    ]:
        """Gọi LLM sinh response cho một Article, có retry và lưu raw.

        Args:
            bundle: Context bundle của Article.
            article: Article gốc.
            state: Trạng thái checkpoint của Article.
            max_retries: Số lần thử tối đa.
            checkpoint: Checkpoint để lưu tiến độ.

        Returns:
            tuple[Optional[RawGenerationResponse], Optional[str], Optional[str], Optional[int]]:
                Response, thông báo lỗi fatal, lỗi cuối cùng và attempt thành công.
        """
        article_id = bundle.article_id
        prompt = build_user_prompt(bundle=bundle)
        system_prompt = build_system_prompt()
        history = self._load_raw_history(article_id=article_id)
        raw_path = f"{RAW_RESPONSES_DIR}/{article_id}.json"
        last_error: Optional[str] = None

        for retry_index in range(1, max_retries + 1):
            attempt_number = len(history) + 1
            state.attempt = attempt_number
            state.raw_response_path = raw_path
            print(
                f"  {article_id}: gọi LLM lần {retry_index}/{max_retries} "
                f"(attempt #{attempt_number})...",
                flush=True,
            )
            try:
                client = self._get_llm_client()
                data = client.generate_json(
                    prompt=prompt,
                    system_prompt=system_prompt,
                )
                history.append(
                    {
                        "attempt": attempt_number,
                        "status": "success",
                        "generated_at": _now_iso(),
                        "article_id": article_id,
                        "response": data,
                    }
                )
                self._save_raw_history(article_id=article_id, history=history)
                response = RawGenerationResponse.model_validate(data)
                if not response.items:
                    raise CustomException(
                        message="LLM trả về items rỗng.",
                        status_code=502,
                        error_code="EMPTY_GENERATION_RESPONSE",
                    )
                return response, None, None, attempt_number
            except Exception as exc:
                error_code = _extract_error_code(exc=exc)
                message = str(exc)
                last_error = message
                state.last_error = message
                history.append(
                    {
                        "attempt": attempt_number,
                        "status": "error",
                        "generated_at": _now_iso(),
                        "article_id": article_id,
                        "error_code": error_code,
                        "error": message,
                    }
                )
                self._save_raw_history(article_id=article_id, history=history)
                self._save_checkpoint(checkpoint=checkpoint)
                if _is_fatal_error(exc=exc, error_code=error_code):
                    return None, message, last_error, None
                if retry_index < max_retries:
                    wait_seconds = _retry_wait_seconds(
                        exc=exc,
                        retry_index=retry_index,
                    )
                    state.retry_count = retry_index
                    print(
                        f"  {article_id}: lỗi {error_code}, chờ {wait_seconds:.1f}s "
                        "trước khi thử lại...",
                        flush=True,
                    )
                    LOGGER.info(
                        "%s lỗi lần %s/%s, chờ %.1fs trước khi thử lại.",
                        article_id,
                        retry_index,
                        max_retries,
                        wait_seconds,
                    )
                    time.sleep(wait_seconds)
        return None, None, last_error, None

    def _process_response(
        self,
        response: RawGenerationResponse,
        bundle: ArticleContextBundle,
        article: dict[str, object],
        start_seq: int,
        attempt: int,
    ) -> tuple[list[QAItemV2], list[dict[str, object]], dict[str, object]]:
        """Hậu xử lý no-drop và validate các item trong response.

        Args:
            response: Response LLM đã parse.
            bundle: Bundle context của Article.
            article: Article gốc.
            start_seq: Số thứ tự QA tạm để tạo ID trước khi append.
            attempt: Attempt sinh ra các row.

        Returns:
            tuple[list[QAItemV2], list[dict[str, object]], dict[str, object]]:
                Tất cả row dựng được, failed item không dựng được và report.
        """
        failures: list[dict[str, object]] = []
        candidate_rows: list[QAItemV2] = []
        for item_index, raw_obj in enumerate(response.items, start=1):
            try:
                raw_item = RawQAItemV2.model_validate(raw_obj)
                temp_id = f"QA_SCENARIO_V2_{start_seq + item_index - 1:06d}"
                row = post_process_item(
                    raw_item=raw_item,
                    candidates=bundle.candidates,
                    article=article,
                    qa_id=temp_id,
                    attempt=attempt,
                    supporting_context=bundle.supporting_context,
                )
                candidate_rows.append(row)
            except Exception as exc:
                failures.append(
                    {
                        "article_id": bundle.article_id,
                        "item_index": item_index,
                        "attempt": attempt,
                        "status": "failed",
                        "reason_code": _extract_error_code(exc=exc),
                        "reason": str(exc),
                        "raw_item": raw_obj,
                    }
                )

        if not candidate_rows:
            return [], failures, {"row_statuses": {}, "groups": {}}

        report = validate_rows(
            rows=[row.model_dump(mode="json") for row in candidate_rows],
            bundles={bundle.article_id: bundle},
        )
        row_status_map = report.get("row_statuses", {})
        status_map = row_status_map if isinstance(row_status_map, dict) else {}
        for row in candidate_rows:
            info = status_map.get(row.id)
            if not isinstance(info, dict):
                row.status = ItemStatus.FAILED
                row.status_reasons = [
                    StatusReason(
                        level=StatusReasonLevel.FAILED,
                        code="VALIDATOR_MISSING_STATUS",
                        message="Validator không trả status cho row.",
                    )
                ]
                continue
            raw_status = str(info.get("status", ItemStatus.FAILED.value))
            row.status = ItemStatus(raw_status)
            raw_reasons = info.get("status_reasons", [])
            row.status_reasons = [
                StatusReason.model_validate(reason)
                for reason in raw_reasons
                if isinstance(reason, dict)
            ]
        return candidate_rows, failures, report

    def _update_soft_target_stats(
        self,
        report: dict[str, object],
        article_id: str,
        soft_target_stats: dict[str, int],
    ) -> None:
        """Cộng dồn thống kê soft target group từ report validate.

        Args:
            report: Report validate của Article.
            article_id: Article hiện tại.
            soft_target_stats: Bộ đếm tích lũy.
        """
        groups = report.get("groups", {})
        if not isinstance(groups, dict):
            return
        for group_info in groups.values():
            if not isinstance(group_info, dict):
                continue
            if str(group_info.get("article_id", "")) != article_id:
                continue
            reasons = group_info.get("status_reasons", [])
            if not isinstance(reasons, list):
                continue
            for reason in reasons:
                if not isinstance(reason, dict):
                    continue
                code = str(reason.get("code", "UNKNOWN"))
                soft_target_stats[code] = soft_target_stats.get(code, 0) + 1

    def _load_raw_history(self, article_id: str) -> list[dict[str, object]]:
        """Đọc lịch sử raw response của một Article.

        Args:
            article_id: Mã Article.

        Returns:
            list[dict[str, object]]: Danh sách lần gọi trước đó.
        """
        raw_path = self.output_dir / RAW_RESPONSES_DIR / f"{article_id}.json"
        if not raw_path.exists():
            return []
        data = FileUtil.load_json_file(file_path=raw_path)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        return []

    def _save_raw_history(
        self,
        article_id: str,
        history: list[dict[str, object]],
    ) -> None:
        """Ghi lịch sử raw response của một Article.

        Args:
            article_id: Mã Article.
            history: Danh sách lần gọi.
        """
        FileUtil.save_json_file(
            data=history,
            dir=self.output_dir / RAW_RESPONSES_DIR,
            file_name=f"{article_id}.json",
        )

    def _build_generation_report(
        self,
        selected_ids: list[str],
        checkpoint: CheckpointDocument,
        rows: list[dict[str, object]],
        processed_count: int,
        skipped_ok: int,
        skipped_warning: int,
        failed_article_ids: list[str],
        rows_this_run: int,
        row_status_counts_this_run: dict[str, int],
        failed_items_this_run: int,
        failed_by_reason: dict[str, int],
        soft_target_stats: dict[str, int],
        elapsed_seconds: float,
        stop_early: bool,
        stop_reason: Optional[str],
        enable_judge: bool,
    ) -> dict[str, object]:
        """Tạo generation_report.json.

        Args:
            selected_ids: Danh sách Article được chọn.
            checkpoint: Checkpoint hiện tại.
            rows: Toàn bộ row trong dataset.
            processed_count: Số Article đã xử lý trong run.
            skipped_ok: Số Article skip vì ok.
            skipped_warning: Số Article skip vì warning.
            failed_article_ids: Article thất bại trong run.
            rows_this_run: Số row sinh mới trong run.
            row_status_counts_this_run: Thống kê status row sinh mới.
            failed_items_this_run: Số failed item trong run.
            failed_by_reason: Thống kê failed item theo lý do.
            soft_target_stats: Thống kê soft target group.
            elapsed_seconds: Thời gian chạy.
            stop_early: Có dừng sớm hay không.
            stop_reason: Lý do dừng sớm.
            enable_judge: Cờ judge.

        Returns:
            dict[str, object]: Dữ liệu report.
        """
        failed_articles = [
            article_id
            for article_id in selected_ids
            if checkpoint.articles[article_id].status == CheckpointStatus.FAILED
        ]
        warning_articles = [
            article_id
            for article_id in selected_ids
            if checkpoint.articles[article_id].status == CheckpointStatus.WARNING
        ]
        ok_articles = [
            article_id
            for article_id in selected_ids
            if checkpoint.articles[article_id].status == CheckpointStatus.OK
        ]
        total_status_counts = {"ok": 0, "warning": 0, "failed": 0}
        distractor_stats = {"0": 0, "1": 0, "2": 0}
        for row in rows:
            status_value = str(row.get("status", ItemStatus.OK.value))
            total_status_counts[status_value] = (
                total_status_counts.get(status_value, 0) + 1
            )
            answer = str(row.get("answer", ""))
            laws = row.get("relevant_laws", [])
            law_count = len(laws) if isinstance(laws, list) else 0
            cited_count = len(extract_citation_ids(answer=answer))
            distractor_count = max(min(law_count - cited_count, 2), 0)
            key = str(distractor_count)
            distractor_stats[key] = distractor_stats.get(key, 0) + 1
        return {
            "status": "stopped_early" if stop_early else "completed",
            "generated_at": _now_iso(),
            "selected_articles": len(selected_ids),
            "processed_articles": processed_count,
            "skipped_ok": skipped_ok,
            "skipped_warning": skipped_warning,
            "ok_article_count": len(ok_articles),
            "warning_article_count": len(warning_articles),
            "failed_article_count": len(failed_articles),
            "failed_articles": failed_articles,
            "warning_articles": warning_articles,
            "failed_articles_this_run": sorted(set(failed_article_ids)),
            "total_rows_in_dataset": len(rows),
            "total_status_counts": total_status_counts,
            "rows_this_run": rows_this_run,
            "row_status_counts_this_run": row_status_counts_this_run,
            "failed_items_this_run": failed_items_this_run,
            "failed_by_reason": failed_by_reason,
            "soft_target_stats": soft_target_stats,
            "distractor_law_stats": distractor_stats,
            "elapsed_seconds": round(elapsed_seconds, 3),
            "stopped_early": stop_early,
            "stop_reason": stop_reason,
            "judge_enabled": enable_judge,
            "prompt_version": PROMPT_VERSION,
        }

    def _build_manifest(
        self,
        rows: list[dict[str, object]],
        skipped_ok: int,
        skipped_warning: int,
        processed_count: int,
        failed_articles: int,
    ) -> DatasetManifestV2:
        """Tạo manifest mô tả dataset V2.

        Args:
            rows: Toàn bộ row trong dataset.
            skipped_ok: Số Article skip vì ok.
            skipped_warning: Số Article skip vì warning.
            processed_count: Số Article đã xử lý.
            failed_articles: Số Article failed.

        Returns:
            DatasetManifestV2: Manifest dataset.
        """
        by_variant: dict[str, int] = {}
        by_reasoning: dict[str, int] = {}
        by_status: dict[str, int] = {"ok": 0, "warning": 0, "failed": 0}
        articles: set[str] = set()
        for row in rows:
            variant = str(row.get("variant_type", ""))
            reasoning = str(row.get("reasoning_type", ""))
            status_value = str(row.get("status", ItemStatus.OK.value))
            article_id = str(row.get("article_id", ""))
            by_variant[variant] = by_variant.get(variant, 0) + 1
            by_reasoning[reasoning] = by_reasoning.get(reasoning, 0) + 1
            by_status[status_value] = by_status.get(status_value, 0) + 1
            if article_id:
                articles.add(article_id)
        return DatasetManifestV2(
            context_file=str(self.context_file),
            generated_at=_now_iso(),
            generator=ManifestGenerator(
                provider=self.settings.llm_provider,
                model=self.settings.llm_model,
            ),
            counts=ManifestCountsV2(
                total=len(rows),
                articles=len(articles),
                by_status=by_status,
                by_variant_type=by_variant,
                by_reasoning_type=by_reasoning,
            ),
            resume=ManifestResume(
                skipped_ok=skipped_ok,
                skipped_warning=skipped_warning,
                processed=processed_count,
                failed_articles=failed_articles,
            ),
        )


def _migrate_checkpoint_data(data: dict[str, object]) -> dict[str, object]:
    """Chuẩn hóa checkpoint cũ sang schema status mới.

    Args:
        data: Dữ liệu checkpoint đọc từ file.

    Returns:
        dict[str, object]: Dữ liệu checkpoint tương thích schema hiện tại.
    """
    migrated = dict(data)
    migrated["schema_version"] = "2.1"
    raw_articles = data.get("articles")
    if not isinstance(raw_articles, dict):
        return migrated
    articles: dict[str, object] = {}
    for article_id, raw_state in raw_articles.items():
        if not isinstance(raw_state, dict):
            continue
        state = dict(raw_state)
        status_value = str(state.get("status", "pending"))
        if status_value == "done":
            state["status"] = "warning"
        if "retry_count" not in state:
            state["retry_count"] = 0
        if "attempt" not in state:
            state["attempt"] = 1 if state.get("status") in {"ok", "warning"} else 0
        if "generated_items" not in state:
            state["generated_items"] = 0
        if "status_counts" not in state:
            state["status_counts"] = {}
        if "group_status" not in state:
            state["group_status"] = {}
        articles[str(article_id)] = state
    migrated["articles"] = articles
    return migrated


def _normalize_question(question: str) -> str:
    """Chuẩn hóa question để kiểm tra trùng.

    Args:
        question: Câu hỏi gốc.

    Returns:
        str: Question đã chuẩn hóa.
    """
    lowered = question.lower().strip()
    lowered = re.sub(r"\s+", " ", lowered)
    lowered = re.sub(r"[\W_]+", " ", lowered, flags=re.UNICODE)
    return lowered.strip()


def _count_row_statuses(rows: list[QAItemV2]) -> dict[str, int]:
    """Đếm số row theo status trong một Article.

    Args:
        rows: Danh sách row.

    Returns:
        dict[str, int]: Bộ đếm ok/warning/failed.
    """
    counts = {"ok": 0, "warning": 0, "failed": 0}
    for row in rows:
        counts[row.status.value] = counts.get(row.status.value, 0) + 1
    return counts


def _is_all_failed_checkpoint(state: ArticleCheckpoint) -> bool:
    """Kiểm tra Article checkpoint warning có toàn bộ row hoặc group failed.

    Args:
        state: Trạng thái checkpoint của Article.

    Returns:
        bool: True nếu mọi row hoặc mọi group đều failed.
    """
    counts = state.status_counts or {}
    total_rows = sum(int(value) for value in counts.values())
    failed_rows = int(counts.get(ItemStatus.FAILED.value, 0))
    if total_rows > 0 and failed_rows == total_rows:
        return True
    group_status = state.group_status or {}
    return bool(group_status) and all(
        str(status_value) == ItemStatus.FAILED.value
        for status_value in group_status.values()
    )


def _extract_group_statuses(
    report: dict[str, object],
    article_id: str,
) -> dict[str, str]:
    """Trích map scenario_group_id -> status của một Article.

    Args:
        report: Report validate.
        article_id: Article hiện tại.

    Returns:
        dict[str, str]: Mapping group_id -> status.
    """
    result: dict[str, str] = {}
    groups = report.get("groups", {})
    if not isinstance(groups, dict):
        return result
    for group_info in groups.values():
        if not isinstance(group_info, dict):
            continue
        if str(group_info.get("article_id", "")) != article_id:
            continue
        group_id = str(group_info.get("scenario_group_id", ""))
        status_value = str(group_info.get("status", "warning"))
        if group_id:
            result[group_id] = status_value
    return result


def _now_iso() -> str:
    """Trả về thời gian UTC hiện tại dạng ISO.

    Returns:
        str: Chuỗi thời gian ISO.
    """
    return datetime.now(timezone.utc).isoformat()


def _extract_error_code(exc: Exception) -> str:
    """Lấy error_code từ exception.

    Args:
        exc: Exception cần xử lý.

    Returns:
        str: Error code.
    """
    if isinstance(exc, CustomException):
        return exc.error_code
    if isinstance(exc, ValidationError):
        return "SCHEMA_VALIDATION"
    return "UNEXPECTED_ERROR"


def _is_fatal_error(exc: Exception, error_code: str) -> bool:
    """Xác định lỗi có phải fatal không nên retry.

    Args:
        exc: Exception cần xử lý.
        error_code: Error code đã trích.

    Returns:
        bool: True nếu nên dừng run.
    """
    if error_code in _FATAL_ERROR_CODES:
        return True
    if isinstance(exc, CustomException) and exc.status_code in (401, 403):
        return True
    return False


def _retry_wait_seconds(exc: Exception, retry_index: int) -> float:
    """Tính thời gian chờ trước lần thử lại kế tiếp.

    Args:
        exc: Exception của lần gọi vừa lỗi.
        retry_index: Chỉ số lần thử hiện tại (bắt đầu từ 1).

    Returns:
        float: Số giây cần chờ.
    """
    message = str(exc)
    if "429" in message or "RESOURCE_EXHAUSTED" in message:
        retry_delay = _extract_retry_delay_seconds(exc=exc)
        if retry_delay is None:
            return 30.0
        return min(retry_delay + 2.0, _RATE_LIMIT_MAX_WAIT_SECONDS)
    schedule_index = min(retry_index - 1, len(_RETRY_WAIT_SCHEDULE_SECONDS) - 1)
    return _RETRY_WAIT_SCHEDULE_SECONDS[schedule_index]
