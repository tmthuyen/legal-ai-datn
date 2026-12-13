"""Gọi LLM và lưu lại mọi lần call."""

from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.llm_client import (
    BaseLLMClient,
    _extract_retry_delay_seconds,
    _is_daily_quota_error,
    _non_retryable_error,
    create_llm_client,
)
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

logger = setup_logger("fact_extraction_llm_runner", "fact_extraction_llm_runner.log")

FATAL_LLM_ERROR_CODES = {
    "LLM_QUOTA_EXHAUSTED",
    "LLM_RATE_LIMITED",
    "LLM_AUTH_FAILED",
    "LLM_PERMISSION_DENIED",
    "LLM_MODEL_NOT_FOUND",
    "LLM_BAD_REQUEST",
}


def _to_fatal_llm_error(error: Exception) -> CustomException | None:
    """Chuyển lỗi API LLM thành lỗi fatal có mã rõ ràng.

    Args:
        error: Exception từ LLM SDK/client.

    Returns:
        CustomException | None: Lỗi fatal nếu có, ngược lại None.
    """
    if _is_daily_quota_error(exc=error):
        delay = _extract_retry_delay_seconds(exc=error)
        delay_text = f" Retry sau khoảng {delay:.0f} giây." if delay else ""
        return CustomException(
            message=(
                "LLM đã hết quota ngày. Không retry để tránh đốt thêm request."
                + delay_text
            ),
            status_code=429,
            error_code="LLM_QUOTA_EXHAUSTED",
        )

    non_retryable = _non_retryable_error(exc=error)
    if non_retryable is not None:
        status_code, error_code, message = non_retryable
        return CustomException(
            message=message,
            status_code=status_code,
            error_code=error_code,
        )

    message = str(error)
    if "429" in message or "RESOURCE_EXHAUSTED" in message:
        delay = _extract_retry_delay_seconds(exc=error)
        delay_text = f" Retry sau khoảng {delay:.0f} giây." if delay else ""
        return CustomException(
            message="LLM bị rate limit." + delay_text,
            status_code=429,
            error_code="LLM_RATE_LIMITED",
        )
    return None


class CallLogStore:
    """Lưu danh sách call LLM vào một file JSON duy nhất."""

    def __init__(self, path: Path) -> None:
        """Khởi tạo store.

        Args:
            path: Đường dẫn file JSON call log.
        """
        self.path = path
        self.records: list[dict[str, Any]] = []
        if path.exists():
            loaded = FileUtil.load_json_file(file_path=path)
            if isinstance(loaded, list):
                self.records = loaded

    def append(self, record: dict[str, Any]) -> None:
        """Thêm một call và ghi lại toàn bộ file.

        Args:
            record: Record call LLM.
        """
        self.records.append(record)
        FileUtil.save_json_file(
            data=self.records,
            dir=self.path.parent,
            file_name=self.path.name,
        )


class LLMRunner:
    """Gọi LLM, retry và lưu mọi attempt accepted/rejected."""

    def __init__(
        self,
        call_log_path: Path,
        settings: Settings | None = None,
        client: BaseLLMClient | None = None,
    ) -> None:
        """Khởi tạo runner.

        Args:
            call_log_path: File JSON lưu call log.
            settings: Cấu hình; mặc định dùng get_settings().
            client: LLM client; mặc định tạo từ settings.
        """
        self.settings = settings or get_settings()
        self.client = client or create_llm_client(settings=self.settings)
        self.call_log = CallLogStore(path=call_log_path)

    def run_json(
        self,
        call_type: str,
        source_id: str,
        row_id: str,
        messages: list[dict[str, str]],
        validator: Callable[[dict[str, Any]], list[str]],
        max_attempts: int = 3,
        response_schema: dict[str, Any] | None = None,
        prompt_version: str = "v1",
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Gọi LLM và validate JSON output.

        Args:
            call_type: Loại call, ``fact`` hoặc ``answer_with_verification``.
            source_id: ID row nguồn.
            row_id: ID row hiện tại.
            messages: Messages system + user.
            validator: Hàm validate trả về danh sách lỗi.
            max_attempts: Số lần thử tối đa.
            response_schema: JSON schema gửi kèm nếu có.
            prompt_version: Phiên bản prompt.
            progress_callback: Callback nhận sự kiện attempt để log tiến trình.

        Returns:
            dict[str, Any]: JSON output đã accept.

        Raises:
            CustomException: Khi hết số lần thử.
        """
        if len(messages) < 2:
            raise CustomException(
                message="Messages phải có ít nhất system + user.",
                status_code=400,
                error_code="INVALID_LLM_MESSAGES",
            )
        system_prompt = messages[0]["content"]
        base_user_prompt = messages[1]["content"]
        retry_context = ""
        last_errors: list[str] = []

        for attempt in range(1, max_attempts + 1):
            raw_response = ""
            parsed: dict[str, Any] = {}
            errors: list[str] = []
            prompt = base_user_prompt
            if retry_context:
                prompt = f"{base_user_prompt}\n\n{retry_context}"
            sent_messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ]
            try:
                self.client._throttle()
                raw_response = self.client._call_model(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    response_schema=response_schema,
                )
                parsed = self.client._parse_json_response(response_text=raw_response)
                errors = validator(parsed)
            except Exception as error:
                fatal_error = _to_fatal_llm_error(error=error)
                if fatal_error is not None:
                    self._save_call(
                        call_type=call_type,
                        source_id=source_id,
                        row_id=row_id,
                        attempt=attempt,
                        status="rejected",
                        messages=sent_messages,
                        raw_response=str(error),
                        parsed_response={},
                        validation_errors=[fatal_error.message],
                        prompt_version=prompt_version,
                        max_attempts=max_attempts,
                        error_code=fatal_error.error_code,
                    )
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "call_type": call_type,
                                "source_id": source_id,
                                "row_id": row_id,
                                "attempt": attempt,
                                "max_attempts": max_attempts,
                                "is_retry": attempt > 1,
                                "status": "fatal",
                                "errors": [fatal_error.message],
                                "error_code": fatal_error.error_code,
                            }
                        )
                    raise fatal_error from error

                errors = [str(error)]
                logger.warning(
                    "LLM call %s %s attempt %s/%s lỗi: %s",
                    call_type,
                    row_id,
                    attempt,
                    max_attempts,
                    error,
                )

            status = "accepted" if not errors else "rejected"
            self._save_call(
                call_type=call_type,
                source_id=source_id,
                row_id=row_id,
                attempt=attempt,
                status=status,
                messages=sent_messages,
                raw_response=raw_response,
                parsed_response=parsed,
                validation_errors=errors,
                prompt_version=prompt_version,
                max_attempts=max_attempts,
            )
            if progress_callback is not None:
                progress_callback(
                    {
                        "call_type": call_type,
                        "source_id": source_id,
                        "row_id": row_id,
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                        "is_retry": attempt > 1,
                        "status": status,
                        "errors": errors,
                    }
                )
            if not errors:
                return parsed

            last_errors = errors
            retry_context = (
                "LẦN TRƯỚC OUTPUT KHÔNG HỢP LỆ.\n"
                f"Lỗi: {'; '.join(errors)}\n"
                f"Output lần trước:\n{raw_response}\n"
                "Hãy giữ nguyên nhiệm vụ gốc và trả lại đúng JSON theo schema. "
                "Không thêm giải thích."
            )

        raise CustomException(
            message=f"LLM output không hợp lệ sau {max_attempts} lần: {last_errors}",
            status_code=502,
            error_code="LLM_OUTPUT_INVALID",
        )

    def _save_call(
        self,
        call_type: str,
        source_id: str,
        row_id: str,
        attempt: int,
        status: str,
        messages: list[dict[str, str]],
        raw_response: str,
        parsed_response: dict[str, Any],
        validation_errors: list[str],
        prompt_version: str,
        max_attempts: int,
        error_code: str | None = None,
    ) -> None:
        """Lưu một attempt call LLM.

        Args:
            call_type: Loại call.
            source_id: ID row nguồn.
            row_id: ID row hiện tại.
            attempt: Số thứ tự attempt.
            status: ``accepted`` hoặc ``rejected``.
            messages: Messages đã gửi.
            raw_response: Response thô.
            parsed_response: Response đã parse.
            validation_errors: Lỗi validate.
            prompt_version: Phiên bản prompt.
            max_attempts: Tổng số attempt tối đa.
            error_code: Mã lỗi fatal nếu có.
        """
        self.call_log.append(
            {
                "call_id": uuid4().hex,
                "source_id": source_id,
                "row_id": row_id,
                "call_type": call_type,
                "attempt": attempt,
                "max_attempts": max_attempts,
                "is_retry": attempt > 1,
                "status": status,
                "error_code": error_code,
                "model": self.settings.llm_model,
                "prompt_version": prompt_version,
                "messages": deepcopy(messages),
                "raw_response": raw_response,
                "parsed_response": parsed_response,
                "validation_errors": validation_errors,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
