"""Service sinh answer có kiểm chứng và validate output."""

import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.fact_extraction.llm_runner import (
    FATAL_LLM_ERROR_CODES,
    LLMRunner,
)
from src.generation.verification.judge import AnswerWithVerificationJudge
from src.generation.verification.prompt_builder import (
    build_answer_messages,
    normalize_facts_payload,
)
from src.generation.verification.validators import (
    ANSWER_RESPONSE_SCHEMA,
    validate_answer_output,
    validate_answer_row,
)
from src.reasoning.rule_service import RuleService
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

PROMPT_VERSION = "answer_with_verification_v2"
ANSWERS_FILE = "answers_with_verification.jsonl"
CALLS_FILE = "answers_with_verification_calls.json"
REPORT_FILE = "answers_with_verification_report.json"
REJECTED_FILE = "rejected.jsonl"
SKIPPED_FILE = "skipped.jsonl"
JUDGE_FILE = "judge_results.jsonl"
CHECKPOINT_DIR = "checkpoint"
CHECKPOINT_META_FILE = "meta.json"


def _dedupe_by_row_id(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Loại record trùng row_id, giữ bản ghi cuối cùng.

    Args:
        records: Danh sách record.

    Returns:
        list[dict[str, Any]]: Danh sách record không trùng row_id.
    """
    deduped: dict[str, dict[str, Any]] = {}
    for record in records:
        key = str(record.get("row_id"))
        deduped[key] = record
    return list(deduped.values())


def _to_record_map(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Chuyển danh sách record thành mapping theo row_id.

    Args:
        records: Danh sách record.

    Returns:
        dict[str, dict[str, Any]]: Mapping row_id -> record.
    """
    result: dict[str, dict[str, Any]] = {}
    for record in records:
        if isinstance(record, dict):
            result[str(record.get("row_id"))] = record
    return result


def _load_optional_jsonl(path: Path) -> list[dict[str, Any]]:
    """Đọc JSONL nếu file tồn tại.

    Args:
        path: Đường dẫn file JSONL.

    Returns:
        list[dict[str, Any]]: Danh sách record; rỗng nếu file không tồn tại.
    """
    if not path.exists():
        return []
    return FileUtil.load_jsonl_file(file_path=path)


class AnswerWithVerificationService:
    """Sinh answer có kiểm chứng từ row scenario gốc."""

    def __init__(
        self,
        input_path: Path,
        output_dir: Path,
        settings: Settings | None = None,
        runner: LLMRunner | None = None,
        max_attempts: int = 3,
        judge: AnswerWithVerificationJudge | None = None,
    ) -> None:
        """Khởi tạo service.

        Args:
            input_path: Đường dẫn file variants.json.
            output_dir: Thư mục output.
            settings: Cấu hình hệ thống; mặc định dùng get_settings().
            runner: LLM runner; mặc định tạo theo output_dir.
            max_attempts: Số lần thử tối đa cho mỗi call LLM.
            judge: Judge tuỳ chọn.
        """
        self.input_path = Path(input_path)
        self.output_dir = Path(output_dir)
        self.checkpoint_dir = self.output_dir / CHECKPOINT_DIR
        self.settings = settings or get_settings()
        self.rule_service = RuleService()
        self.max_attempts = max(1, max_attempts)
        self.runner = runner or LLMRunner(
            call_log_path=self.output_dir / CALLS_FILE,
            settings=self.settings,
        )
        self._judge = judge
        self._state_id = ""
        self.logger = setup_logger(
            "answer_with_verification_service",
            "answer_with_verification_service.log",
        )

    def run(
        self,
        limit: int | None = None,
        row_ids: list[str] | None = None,
        force: bool = False,
        enable_judge: bool = False,
    ) -> dict[str, Any]:
        """Chạy sinh answer có kiểm chứng cho các row scenario gốc.

        Args:
            limit: Giới hạn số row đầu tiên; None là chạy tất cả.
            row_ids: Danh sách row_id cần chạy; None là chạy tất cả.
            force: Chạy lại dù đã có output/checkpoint.
            enable_judge: Có chạy LLM judge sau khi sinh không.

        Returns:
            dict[str, Any]: Summary của lần chạy.

        Raises:
            CustomException: Khi không tìm thấy row_id yêu cầu.
        """
        all_rows = self._load_input_rows()
        selected_rows = self._filter_rows(
            rows=all_rows,
            limit=limit,
            row_ids=row_ids,
        )
        self._state_id = self._resolve_checkpoint_state(force=force)

        existing_output, skipped_records, rejected_records, judge_records = (
            self._load_resume_state(force=force)
        )
        output_map: dict[str, dict[str, Any]] = {
            str(row.get("row_id")): row
            for row in existing_output
            if isinstance(row, dict)
        }
        skipped_map = _to_record_map(skipped_records)
        rejected_map = _to_record_map(rejected_records)
        judge_map = _to_record_map(judge_records)

        resumed = 0
        processed = 0
        generated = 0
        fatal_error: dict[str, Any] | None = None

        for index, source_row in enumerate(selected_rows, start=1):
            row_id = str(source_row.get("row_id"))
            existing_row = output_map.get(row_id)
            if existing_row is not None and self._has_answer(existing_row):
                resumed += 1
                continue

            output_row = self._prepare_output_row(source_row=source_row)
            processed += 1
            skipped_record: dict[str, Any] | None = None
            rejected_record: dict[str, Any] | None = None
            skipped_map.pop(row_id, None)
            rejected_map.pop(row_id, None)

            selected_results, state_results, working_facts = self._verify_and_select(
                output_row=output_row
            )
            if not selected_results:
                output_row["verification"] = {
                    "results": [],
                    "working_facts": working_facts,
                    "rendered": {"verified_facts": "", "rule_verification": ""},
                }
                skipped_record = self._build_skipped_record(
                    row=output_row,
                    state_results=state_results,
                )
                skipped_map[row_id] = skipped_record
                output_map[row_id] = output_row
                self._save_row_checkpoint(
                    row_id=row_id,
                    output_row=output_row,
                    skipped_record=skipped_map.get(row_id),
                    rejected_record=rejected_map.get(row_id),
                    judge_map=judge_map,
                )
                continue

            facts_payload = normalize_facts_payload(output_row.get("facts") or {})
            verified_facts = self.rule_service.render_verified_facts(
                facts=facts_payload
            )
            rules = (output_row.get("rules") or {}).get("rule_bundle") or []
            rule_verification = self.rule_service.render_verification(
                results=selected_results,
                rules=rules,
                facts=facts_payload,
                working_facts=working_facts,
            )
            output_row["verification"] = {
                "results": selected_results,
                "working_facts": working_facts,
                "rendered": {
                    "verified_facts": verified_facts,
                    "rule_verification": rule_verification,
                },
            }

            messages = build_answer_messages(
                row=output_row,
                rule_service=self.rule_service,
            )
            if not messages:
                skipped_record = self._build_skipped_record(
                    row=output_row,
                    state_results=state_results,
                )
                skipped_map[row_id] = skipped_record
                output_map[row_id] = output_row
                self._save_row_checkpoint(
                    row_id=row_id,
                    output_row=output_row,
                    skipped_record=skipped_map.get(row_id),
                    rejected_record=rejected_map.get(row_id),
                    judge_map=judge_map,
                )
                continue

            self.logger.info(
                "[ANSWER][%s/%s] row %s start",
                index,
                len(selected_rows),
                row_id,
            )
            try:
                parsed = self.runner.run_json(
                    call_type="answer_with_verification",
                    source_id=str(output_row.get("source_id")),
                    row_id=row_id,
                    messages=messages,
                    validator=lambda output, current_row=output_row: (
                        validate_answer_output(parsed=output, row=current_row)
                    ),
                    max_attempts=self.max_attempts,
                    response_schema=ANSWER_RESPONSE_SCHEMA,
                    prompt_version=PROMPT_VERSION,
                    progress_callback=self._progress_callback(row_id=row_id),
                )
                answer = str(parsed.get("answer", "")).strip()
                output_row["answers"]["with_verification"] = answer
                generated += 1
                self.logger.info(
                    "[ANSWER][%s/%s] row %s done",
                    index,
                    len(selected_rows),
                    row_id,
                )
            except CustomException as error:
                rejected_record = {
                    "row_id": row_id,
                    "source_id": str(output_row.get("source_id")),
                    "reason": (
                        "llm_fatal"
                        if error.error_code in FATAL_LLM_ERROR_CODES
                        else "llm_output_invalid"
                    ),
                    "error_code": error.error_code,
                    "errors": [error.message],
                }
                rejected_map[row_id] = rejected_record
                self.logger.error("Sinh answer lỗi cho %s: %s", row_id, error)
                output_map[row_id] = output_row
                self._save_row_checkpoint(
                    row_id=row_id,
                    output_row=output_row,
                    skipped_record=skipped_map.get(row_id),
                    rejected_record=rejected_map.get(row_id),
                    judge_map=judge_map,
                )
                if error.error_code in FATAL_LLM_ERROR_CODES:
                    fatal_error = {
                        "row_id": row_id,
                        "error_code": error.error_code,
                        "message": error.message,
                    }
                    break
                continue
            except Exception as error:
                rejected_record = {
                    "row_id": row_id,
                    "source_id": str(output_row.get("source_id")),
                    "reason": "unexpected_error",
                    "error_code": None,
                    "errors": [str(error)],
                }
                rejected_map[row_id] = rejected_record
                self.logger.error("Sinh answer lỗi cho %s: %s", row_id, error)
                output_map[row_id] = output_row
                self._save_row_checkpoint(
                    row_id=row_id,
                    output_row=output_row,
                    skipped_record=skipped_map.get(row_id),
                    rejected_record=rejected_map.get(row_id),
                    judge_map=judge_map,
                )
                continue

            output_map[row_id] = output_row
            self._save_row_checkpoint(
                row_id=row_id,
                output_row=output_row,
                skipped_record=skipped_map.get(row_id),
                rejected_record=rejected_map.get(row_id),
                judge_map=judge_map,
            )

        output_rows = self._ordered_output_rows(
            all_rows=all_rows,
            output_map=output_map,
        )

        if enable_judge:
            self._apply_judge(
                output_rows=output_rows,
                skipped_map=skipped_map,
                rejected_map=rejected_map,
                judge_map=judge_map,
            )

        skipped_list = list(skipped_map.values())
        rejected_list = list(rejected_map.values())
        judge_list = list(judge_map.values())

        self._write_outputs(
            output_rows=output_rows,
            skipped_records=skipped_list,
            rejected_records=rejected_list,
            judge_records=judge_list,
            enable_judge=enable_judge,
        )
        report = self._build_report(
            selected_rows=selected_rows,
            output_rows=output_rows,
            skipped_records=skipped_list,
            rejected_records=rejected_list,
            judge_records=judge_list,
            resumed=resumed,
            processed=processed,
            generated=generated,
            enable_judge=enable_judge,
            fatal_error=fatal_error,
        )
        FileUtil.save_json_object(
            data=report,
            dir=self.output_dir,
            file_name=REPORT_FILE,
        )
        return report

    def _load_input_rows(self) -> list[dict[str, Any]]:
        """Đọc danh sách row scenario từ file input.

        Returns:
            list[dict[str, Any]]: Danh sách row.

        Raises:
            CustomException: Khi file input không phải JSON list.
        """
        data = FileUtil.load_json_file(file_path=self.input_path)
        if not isinstance(data, list):
            raise CustomException(
                message="Input phải là JSON list các row scenario.",
                status_code=400,
                error_code="INVALID_INPUT_FORMAT",
            )
        return [row for row in data if isinstance(row, dict)]

    @staticmethod
    def _filter_rows(
        rows: list[dict[str, Any]],
        limit: int | None,
        row_ids: list[str] | None,
    ) -> list[dict[str, Any]]:
        """Lọc row theo row_id và giới hạn số lượng.

        Args:
            rows: Danh sách row input.
            limit: Giới hạn số row.
            row_ids: Danh sách row_id cần lấy.

        Returns:
            list[dict[str, Any]]: Danh sách row đã lọc.

        Raises:
            CustomException: Khi row_id yêu cầu không tồn tại.
        """
        selected = rows
        if row_ids:
            wanted = set(row_ids)
            selected = [row for row in rows if str(row.get("row_id")) in wanted]
            found = {str(row.get("row_id")) for row in selected}
            missing = [row_id for row_id in row_ids if row_id not in found]
            if missing:
                raise CustomException(
                    message=f"Không tìm thấy row_id: {missing}",
                    status_code=404,
                    error_code="ROW_NOT_FOUND",
                )
        if limit is not None:
            selected = selected[: max(0, limit)]
        return selected

    def _resolve_checkpoint_state(self, force: bool) -> str:
        """Xác định state_id cho checkpoint và ghi meta.

        Args:
            force: Tạo state mới, bỏ qua checkpoint cũ.

        Returns:
            str: State ID hiện tại.
        """
        meta_path = self.checkpoint_dir / CHECKPOINT_META_FILE
        if not force and meta_path.exists():
            meta = FileUtil.load_json_file(file_path=meta_path)
            if isinstance(meta, dict) and meta.get("state_id"):
                return str(meta["state_id"])
        state_id = uuid4().hex
        FileUtil.save_json_object(
            data={
                "state_id": state_id,
                "prompt_version": PROMPT_VERSION,
                "input_path": str(self.input_path),
                "created_at": datetime.now().isoformat(timespec="seconds"),
            },
            dir=self.checkpoint_dir,
            file_name=CHECKPOINT_META_FILE,
        )
        return state_id

    def _load_resume_state(
        self,
        force: bool,
    ) -> tuple[
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        """Đọc output, skipped, rejected, judge cũ và checkpoint để resume.

        Args:
            force: Bỏ qua toàn bộ trạng thái cũ.

        Returns:
            tuple: output_rows, skipped_records, rejected_records, judge_records.
        """
        if force:
            return [], [], [], []

        output_rows = _load_optional_jsonl(self.output_dir / ANSWERS_FILE)
        skipped_records = _load_optional_jsonl(self.output_dir / SKIPPED_FILE)
        rejected_records = _load_optional_jsonl(self.output_dir / REJECTED_FILE)
        judge_records = _load_optional_jsonl(self.output_dir / JUDGE_FILE)

        if self.checkpoint_dir.exists():
            for path in sorted(self.checkpoint_dir.glob("*.json")):
                if path.name == CHECKPOINT_META_FILE:
                    continue
                try:
                    checkpoint = FileUtil.load_json_file(file_path=path)
                except Exception:
                    continue
                if not isinstance(checkpoint, dict):
                    continue
                if checkpoint.get("state_id") != self._state_id:
                    continue
                row = checkpoint.get("row")
                if isinstance(row, dict):
                    output_rows.append(row)
                skipped_record = checkpoint.get("skipped_record")
                if isinstance(skipped_record, dict):
                    skipped_records.append(skipped_record)
                rejected_record = checkpoint.get("rejected_record")
                if isinstance(rejected_record, dict):
                    rejected_records.append(rejected_record)
                judge_record = checkpoint.get("judge_record")
                if isinstance(judge_record, dict):
                    judge_records.append(judge_record)

        return (
            list(_to_record_map(output_rows).values()),
            _dedupe_by_row_id(skipped_records),
            _dedupe_by_row_id(rejected_records),
            _dedupe_by_row_id(judge_records),
        )

    def _save_row_checkpoint(
        self,
        row_id: str,
        output_row: dict[str, Any],
        skipped_record: dict[str, Any] | None,
        rejected_record: dict[str, Any] | None,
        judge_map: dict[str, dict[str, Any]],
    ) -> None:
        """Ghi checkpoint của một row ngay sau khi xử lý xong.

        Args:
            row_id: Row ID.
            output_row: Row output.
            skipped_record: Record skipped nếu có.
            rejected_record: Record rejected nếu có.
            judge_map: Mapping judge record theo row_id.
        """
        FileUtil.save_json_object(
            data={
                "state_id": self._state_id,
                "row_id": row_id,
                "row": output_row,
                "skipped_record": skipped_record,
                "rejected_record": rejected_record,
                "judge_record": judge_map.get(row_id),
            },
            dir=self.checkpoint_dir,
            file_name=self._checkpoint_file_name(row_id=row_id),
        )

    @staticmethod
    def _checkpoint_file_name(row_id: str) -> str:
        """Tạo tên file checkpoint cố định cho một row_id.

        Args:
            row_id: Row ID.

        Returns:
            str: Tên file JSON.
        """
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", row_id)
        return f"{safe_name}.json"

    @staticmethod
    def _ordered_output_rows(
        all_rows: list[dict[str, Any]],
        output_map: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Sắp xếp row output theo thứ tự input, giữ row ngoài phạm vi.

        Args:
            all_rows: Toàn bộ row input.
            output_map: Mapping row_id -> row output.

        Returns:
            list[dict[str, Any]]: Danh sách row output đã sắp xếp.
        """
        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in all_rows:
            row_id = str(row.get("row_id"))
            if row_id in output_map:
                ordered.append(output_map[row_id])
                seen.add(row_id)
        for row_id, row in output_map.items():
            if row_id not in seen:
                ordered.append(row)
        return ordered

    @staticmethod
    def _prepare_output_row(source_row: dict[str, Any]) -> dict[str, Any]:
        """Tạo bản sao row output từ row gốc.

        Args:
            source_row: Row scenario gốc trong variants.json.

        Returns:
            dict[str, Any]: Row output đã bỏ variants, giữ nguyên dữ liệu gốc.
        """
        output_row = deepcopy(source_row)
        output_row.pop("variants", None)
        answers = output_row.get("answers")
        if not isinstance(answers, dict):
            answers = {}
        answers.setdefault("original", None)
        answers["with_verification"] = None
        output_row["answers"] = answers
        return output_row

    def _verify_and_select(
        self,
        output_row: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """Verify deterministic và chọn verified results.

        Args:
            output_row: Row output đang xử lý.

        Returns:
            tuple: selected results, toàn bộ results, working_facts.
        """
        rules = (output_row.get("rules") or {}).get("rule_bundle") or []
        facts_payload = output_row.get("facts") or {}
        facts = facts_payload.get("values")
        if not isinstance(facts, dict):
            facts = facts_payload.get("facts") or {}
        if not rules:
            return [], [], dict(facts)
        state = self.rule_service.verify_rules_with_state(rules=rules, facts=facts)
        state_results = state.get("results") or []
        working_facts = state.get("working_facts")
        if not isinstance(working_facts, dict):
            working_facts = dict(facts)
        selected_results = self.rule_service.select_answerable_results(
            results=state_results
        )
        return selected_results, state_results, working_facts

    @staticmethod
    def _build_skipped_record(
        row: dict[str, Any],
        state_results: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Tạo record cho row bị skip do không có verified result.

        Args:
            row: Row output.
            state_results: Toàn bộ kết quả verify.

        Returns:
            dict[str, Any]: Record skipped.
        """
        return {
            "row_id": str(row.get("row_id")),
            "source_id": str(row.get("source_id")),
            "reason": "no_verified_results",
            "results_statuses": [
                {
                    "rule_id": result.get("rule_id"),
                    "rule_status": result.get("rule_status"),
                    "applicability_status": result.get("applicability_status"),
                    "compliance_status": result.get("compliance_status"),
                }
                for result in state_results
                if isinstance(result, dict)
            ],
        }

    @staticmethod
    def _has_answer(row: dict[str, Any]) -> bool:
        """Kiểm tra row đã có answer with_verification chưa.

        Args:
            row: Row output.

        Returns:
            bool: True nếu có answer non-empty.
        """
        answer = (row.get("answers") or {}).get("with_verification")
        return isinstance(answer, str) and bool(answer.strip())

    def _progress_callback(
        self,
        row_id: str,
    ) -> Callable[[dict[str, Any]], None]:
        """Tạo callback log tiến trình gọi LLM.

        Args:
            row_id: ID row hiện tại.

        Returns:
            Callable: Callback nhận sự kiện attempt.
        """

        def callback(event: dict[str, Any]) -> None:
            """Ghi log sự kiện attempt LLM.

            Args:
                event: Sự kiện từ LLMRunner.
            """
            errors = "; ".join(str(item) for item in event.get("errors", []))
            self.logger.info(
                "[LLM][%s] attempt %s/%s | %s%s",
                row_id,
                event.get("attempt"),
                event.get("max_attempts"),
                str(event.get("status")).upper(),
                f" | {errors}" if errors else "",
            )

        return callback

    def _get_judge(self) -> AnswerWithVerificationJudge:
        """Lấy hoặc khởi tạo judge.

        Returns:
            AnswerWithVerificationJudge: Judge dùng cho lần chạy.
        """
        if self._judge is None:
            self._judge = AnswerWithVerificationJudge(settings=self.settings)
        return self._judge

    def _apply_judge(
        self,
        output_rows: list[dict[str, Any]],
        skipped_map: dict[str, dict[str, Any]],
        rejected_map: dict[str, dict[str, Any]],
        judge_map: dict[str, dict[str, Any]],
    ) -> None:
        """Chạy LLM judge cho các row có answer.

        Args:
            output_rows: Danh sách row output.
            skipped_map: Mapping skipped record theo row_id.
            rejected_map: Mapping rejected record theo row_id.
            judge_map: Mapping judge record theo row_id.
        """
        judge = self._get_judge()
        for row in output_rows:
            if not self._has_answer(row):
                continue
            row_id = str(row.get("row_id"))
            existing_judge = judge_map.get(row_id)
            if (
                isinstance(existing_judge, dict)
                and existing_judge.get("verdict") == "PASS"
            ):
                continue
            try:
                result = judge.judge(row=row)
                verdict = str(result.get("verdict"))
                judge_map[row_id] = {
                    "row_id": row_id,
                    "source_id": str(row.get("source_id")),
                    **result,
                }
                if verdict != "PASS":
                    row["answers"]["with_verification"] = None
                    rejected_map[row_id] = {
                        "row_id": row_id,
                        "source_id": str(row.get("source_id")),
                        "reason": "judge_fail",
                        "error_code": None,
                        "errors": result.get("issues") or ["Judge FAIL"],
                    }
            except Exception as error:
                judge_map[row_id] = {
                    "row_id": row_id,
                    "source_id": str(row.get("source_id")),
                    "verdict": "ERROR",
                    "issues": [str(error)],
                }
                row["answers"]["with_verification"] = None
                rejected_map[row_id] = {
                    "row_id": row_id,
                    "source_id": str(row.get("source_id")),
                    "reason": "judge_error",
                    "error_code": None,
                    "errors": [str(error)],
                }
            self._save_row_checkpoint(
                row_id=row_id,
                output_row=row,
                skipped_record=skipped_map.get(row_id),
                rejected_record=rejected_map.get(row_id),
                judge_map=judge_map,
            )

    def _write_outputs(
        self,
        output_rows: list[dict[str, Any]],
        skipped_records: list[dict[str, Any]],
        rejected_records: list[dict[str, Any]],
        judge_records: list[dict[str, Any]],
        enable_judge: bool,
    ) -> None:
        """Ghi các file output bằng FileUtil.

        Args:
            output_rows: Row output chính.
            skipped_records: Record row skipped.
            rejected_records: Record row rejected.
            judge_records: Record kết quả judge.
            enable_judge: Có ghi file judge hay không.
        """
        FileUtil.save_jsonl_file(
            data=output_rows,
            dir=self.output_dir,
            file_name=ANSWERS_FILE,
        )
        FileUtil.save_jsonl_file(
            data=skipped_records,
            dir=self.output_dir,
            file_name=SKIPPED_FILE,
        )
        FileUtil.save_jsonl_file(
            data=rejected_records,
            dir=self.output_dir,
            file_name=REJECTED_FILE,
        )
        if enable_judge or judge_records:
            FileUtil.save_jsonl_file(
                data=judge_records,
                dir=self.output_dir,
                file_name=JUDGE_FILE,
            )
        calls_path = self.output_dir / CALLS_FILE
        if not calls_path.exists():
            FileUtil.save_json_file(
                data=[],
                dir=self.output_dir,
                file_name=CALLS_FILE,
            )

    def _build_report(
        self,
        selected_rows: list[dict[str, Any]],
        output_rows: list[dict[str, Any]],
        skipped_records: list[dict[str, Any]],
        rejected_records: list[dict[str, Any]],
        judge_records: list[dict[str, Any]],
        resumed: int,
        processed: int,
        generated: int,
        enable_judge: bool,
        fatal_error: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Tạo report tổng hợp cho lần chạy.

        Args:
            selected_rows: Row input được chọn chạy.
            output_rows: Row output.
            skipped_records: Record skipped.
            rejected_records: Record rejected.
            judge_records: Record judge.
            resumed: Số row resume từ output cũ.
            processed: Số row đã xử lý trong lần chạy.
            generated: Số answer sinh thành công trong lần chạy.
            enable_judge: Có bật judge không.
            fatal_error: Lỗi fatal nếu có.

        Returns:
            dict[str, Any]: Report.
        """
        rows_with_answer = sum(1 for row in output_rows if self._has_answer(row))
        judge_pass = sum(
            1 for record in judge_records if record.get("verdict") == "PASS"
        )
        judge_fail = sum(
            1 for record in judge_records if record.get("verdict") == "FAIL"
        )
        judge_error = sum(
            1 for record in judge_records if record.get("verdict") == "ERROR"
        )
        return {
            "input_path": str(self.input_path),
            "output_dir": str(self.output_dir),
            "provider": self.settings.llm_provider,
            "model": self.settings.llm_model,
            "prompt_version": PROMPT_VERSION,
            "max_attempts": self.max_attempts,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "checkpoint_state_id": self._state_id,
            "counts": {
                "selected_input_rows": len(selected_rows),
                "output_rows": len(output_rows),
                "rows_with_answer": rows_with_answer,
                "rows_without_answer": len(output_rows) - rows_with_answer,
                "skipped": len(skipped_records),
                "rejected": len(rejected_records),
                "resumed": resumed,
                "processed": processed,
                "generated": generated,
            },
            "fatal_error": fatal_error,
            "judge": {
                "enabled": enable_judge,
                "judged": len(judge_records),
                "pass": judge_pass,
                "fail": judge_fail,
                "error": judge_error,
            },
            "skipped_row_ids": [record.get("row_id") for record in skipped_records],
            "rejected_row_ids": [record.get("row_id") for record in rejected_records],
            "files": {
                "answers": ANSWERS_FILE,
                "calls": CALLS_FILE,
                "report": REPORT_FILE,
                "rejected": REJECTED_FILE,
                "skipped": SKIPPED_FILE,
                "judge": JUDGE_FILE if enable_judge or judge_records else None,
            },
        }


def validate_answers_file(
    input_path: Path,
    report_path: Path | None = None,
    enable_judge: bool = False,
    settings: Settings | None = None,
    judge: AnswerWithVerificationJudge | None = None,
) -> dict[str, Any]:
    """Validate file answers_with_verification.jsonl và ghi report.

    Args:
        input_path: Đường dẫn file JSONL hoặc thư mục chứa file.
        report_path: Đường dẫn report; mặc định đặt cạnh file input.
        enable_judge: Có chạy LLM judge không.
        settings: Cấu hình hệ thống; mặc định dùng get_settings().
        judge: Judge tuỳ chọn.

    Returns:
        dict[str, Any]: Report validate.

    Raises:
        CustomException: Khi không tìm thấy file answers.
    """
    path = Path(input_path)
    if path.is_dir():
        answers_path = path / ANSWERS_FILE
        default_report_dir = path
    else:
        answers_path = path
        default_report_dir = path.parent
    if not answers_path.exists():
        raise CustomException(
            message=f"Không tìm thấy file answers: {answers_path}",
            status_code=404,
            error_code="ANSWERS_FILE_NOT_FOUND",
        )
    rows = FileUtil.load_jsonl_file(file_path=answers_path)
    valid_rows = 0
    rows_with_answer = 0
    errors: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not AnswerWithVerificationService._has_answer(row):
            continue
        rows_with_answer += 1
        row_errors = validate_answer_row(row=row)
        if row_errors:
            errors.append(
                {
                    "row_id": row.get("row_id"),
                    "source_id": row.get("source_id"),
                    "errors": row_errors,
                }
            )
        else:
            valid_rows += 1

    judge_summary: dict[str, Any] = {"enabled": False}
    if enable_judge:
        active_judge = judge or AnswerWithVerificationJudge(
            settings=settings or get_settings()
        )
        judge_records: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(
                row, dict
            ) or not AnswerWithVerificationService._has_answer(row):
                continue
            try:
                result = active_judge.judge(row=row)
                judge_records.append(
                    {
                        "row_id": row.get("row_id"),
                        "source_id": row.get("source_id"),
                        **result,
                    }
                )
            except Exception as error:
                judge_records.append(
                    {
                        "row_id": row.get("row_id"),
                        "source_id": row.get("source_id"),
                        "verdict": "ERROR",
                        "issues": [str(error)],
                    }
                )
        if report_path is not None:
            FileUtil.save_jsonl_file(
                data=judge_records,
                dir=Path(report_path).parent,
                file_name="judge_validation_results.jsonl",
            )
        judge_summary = {
            "enabled": True,
            "judged": len(judge_records),
            "pass": sum(
                1 for record in judge_records if record.get("verdict") == "PASS"
            ),
            "fail": sum(
                1 for record in judge_records if record.get("verdict") == "FAIL"
            ),
            "error": sum(
                1 for record in judge_records if record.get("verdict") == "ERROR"
            ),
        }

    report = {
        "input_path": str(answers_path),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "total_rows": len(rows),
        "rows_with_answer": rows_with_answer,
        "rows_without_answer": len(rows) - rows_with_answer,
        "valid_rows": valid_rows,
        "invalid_rows": len(errors),
        "errors": errors,
        "judge": judge_summary,
    }
    target_report = (
        Path(report_path)
        if report_path is not None
        else default_report_dir / "validation_report.json"
    )
    FileUtil.save_json_object(
        data=report,
        dir=target_report.parent,
        file_name=target_report.name,
    )
    return report
