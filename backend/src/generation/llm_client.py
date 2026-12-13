"""Client gọi LLM để sinh dữ liệu QA.

Module này cung cấp interface chung, client Gemini, client OpenAI-compatible,
retry và parse JSON response.
"""

import json
import re
import time
from typing import Optional

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.utils.logger import setup_logger

RETRY_DELAY_PATTERN = re.compile(
    r"(?:['\"]retryDelay['\"]\s*:\s*['\"]|Please retry in\s+|"
    r"Please try again in\s+)(\d+(?:\.\d+)?)s"
)


class BaseLLMClient:
    """Interface chung cho các LLM client."""

    provider_name = "LLM"

    def __init__(
        self,
        settings: Optional[Settings],
        logger_name: str,
        log_filename: str,
    ) -> None:
        """Khởi tạo client.

        Args:
            settings: Cấu hình hệ thống. Nếu không truyền, dùng `get_settings()`.
            logger_name: Tên logger.
            log_filename: Tên file log.

        Raises:
            CustomException: Khi thiếu API key hoặc thiếu dependency.
        """
        self.settings = settings or get_settings()
        self.logger = setup_logger(name=logger_name, filename=log_filename)
        self._last_call_at = 0.0
        self._validate_settings()
        self._client = self._create_client()

        print(
            f"Initialized {self.provider_name} client with model: {self.settings.llm_model}"
        )

    def _validate_settings(self) -> None:
        """Kiểm tra cấu hình bắt buộc trước khi gọi API.

        Raises:
            NotImplementedError: Nếu lớp con chưa cài đặt.
        """
        raise NotImplementedError

    def _create_client(self) -> object:
        """Tạo SDK client.

        Returns:
            object: Đối tượng client của SDK.

        Raises:
            NotImplementedError: Nếu lớp con chưa cài đặt.
        """
        raise NotImplementedError

    def _call_model(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        response_schema: Optional[dict[str, object]] = None,
    ) -> str:
        """Gọi model và trả về text response.

        Args:
            prompt: Prompt người dùng.
            system_prompt: Prompt hệ thống.
            response_schema: JSON schema mong muốn cho response.

        Returns:
            str: Nội dung text từ model.

        Raises:
            NotImplementedError: Nếu lớp con chưa cài đặt.
        """
        raise NotImplementedError

    def _throttle(self) -> None:
        """Giữ khoảng cách tối thiểu giữa các lần gọi API.

        Hàm giúp tránh vượt giới hạn request/phút khi sinh nhiều QA hoặc chấm
        judge liên tiếp.
        """
        interval = max(self.settings.llm_min_request_interval_seconds, 0.0)
        if interval <= 0 or self._last_call_at <= 0:
            self._last_call_at = time.monotonic()
            return
        elapsed = time.monotonic() - self._last_call_at
        remaining = interval - elapsed
        if remaining > 0:
            time.sleep(remaining)
        self._last_call_at = time.monotonic()

    def generate_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        response_schema: Optional[dict[str, object]] = None,
    ) -> dict[str, object]:
        """Sinh nội dung JSON từ LLM.

        Args:
            prompt: Prompt người dùng.
            system_prompt: Prompt hệ thống.
            response_schema: JSON schema mong muốn cho response.

        Returns:
            dict[str, object]: Dữ liệu JSON đã parse.

        Raises:
            CustomException: Khi gọi API thất bại hoặc response không hợp lệ.
        """
        last_error: Optional[Exception] = None
        for attempt in range(1, self.settings.llm_max_retries + 1):
            try:
                self._throttle()
                response_text = self._call_model(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    response_schema=response_schema,
                )
                return self._parse_json_response(response_text=response_text)
            except Exception as exc:
                last_error = exc
                self.logger.warning(
                    "%s generate_json thất bại ở lần thử %s/%s: %s",
                    self.provider_name,
                    attempt,
                    self.settings.llm_max_retries,
                    exc,
                )
                if _is_daily_quota_error(exc=exc):
                    retry_delay = _extract_retry_delay_seconds(exc=exc)
                    delay_text = (
                        f" Cần chờ khoảng {retry_delay:.0f} giây."
                        if retry_delay is not None
                        else ""
                    )
                    raise CustomException(
                        message=(
                            "LLM đã hết quota hoặc credit. Dừng sinh để tránh "
                            f"retry vô ích.{delay_text}"
                        ),
                        status_code=429,
                        error_code="LLM_QUOTA_EXHAUSTED",
                    ) from exc
                non_retryable = _non_retryable_error(exc=exc)
                if non_retryable is not None:
                    status_code, error_code, message = non_retryable
                    raise CustomException(
                        message=message,
                        status_code=status_code,
                        error_code=error_code,
                    ) from exc
                if attempt < self.settings.llm_max_retries:
                    wait_seconds = _rate_limit_wait_seconds(
                        exc=exc,
                        max_wait=self.settings.llm_retry_max_wait_seconds,
                    )
                    if wait_seconds is None:
                        wait_seconds = float(min(2 * attempt, 5))
                    self.logger.info(
                        "Chờ %.1f giây trước khi thử lại %s.",
                        wait_seconds,
                        self.provider_name,
                    )
                    time.sleep(wait_seconds)

        raise CustomException(
            message=f"Không thể sinh JSON từ {self.provider_name}: {last_error}",
            status_code=502,
            error_code="LLM_GENERATION_FAILED",
        )

    def _parse_json_response(self, response_text: str) -> dict[str, object]:
        """Parse JSON từ response text.

        Hàm chấp nhận object, array (bọc thành ``{"items": [...]}``) và chuỗi
        JSON bị encode hai lần.

        Args:
            response_text: Chuỗi response từ model.

        Returns:
            dict[str, object]: JSON object đã parse.

        Raises:
            CustomException: Khi response không phải JSON hợp lệ.
        """
        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise CustomException(
                message=(
                    f"{self.provider_name} trả về JSON không hợp lệ: {exc}. "
                    f"Raw: {_response_snippet(response_text=response_text)}"
                ),
                status_code=502,
                error_code="INVALID_LLM_JSON",
            ) from exc

        if isinstance(parsed, str):
            try:
                parsed = json.loads(parsed)
            except json.JSONDecodeError as exc:
                raise CustomException(
                    message=(
                        f"{self.provider_name} trả về JSON string không parse được: "
                        f"{exc}. Raw: {_response_snippet(response_text=response_text)}"
                    ),
                    status_code=502,
                    error_code="INVALID_LLM_JSON",
                ) from exc

        if isinstance(parsed, list):
            parsed = {"items": parsed}

        if not isinstance(parsed, dict):
            raise CustomException(
                message=(
                    f"{self.provider_name} response phải là JSON object hoặc array. "
                    f"Raw: {_response_snippet(response_text=response_text)}"
                ),
                status_code=502,
                error_code="INVALID_LLM_JSON_TYPE",
            )

        items = parsed.get("items")
        if isinstance(items, str):
            try:
                parsed["items"] = json.loads(items)
            except json.JSONDecodeError:
                pass

        return parsed


class GeminiClient(BaseLLMClient):
    """Client gọi Gemini API cho tác vụ sinh JSON."""

    provider_name = "Gemini"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        """Khởi tạo Gemini client.

        Args:
            settings: Cấu hình hệ thống. Nếu không truyền, dùng `get_settings()`.
        """
        super().__init__(
            settings=settings,
            logger_name="gemini_client",
            log_filename="gemini_client.log",
        )

    def _validate_settings(self) -> None:
        """Kiểm tra cấu hình bắt buộc trước khi gọi API.

        Raises:
            CustomException: Khi thiếu Gemini API key.
        """
        if not self.settings.gemini_api_key:
            raise CustomException(
                message="Thiếu GEMINI_API_KEY trong cấu hình.",
                status_code=500,
                error_code="MISSING_GEMINI_API_KEY",
            )

    def _create_client(self) -> object:
        """Tạo Gemini SDK client.

        Returns:
            object: Đối tượng client của `google.genai`.

        Raises:
            CustomException: Khi chưa cài dependency `google-genai`.
        """
        try:
            from google import genai
        except ImportError as exc:
            raise CustomException(
                message="Chưa cài dependency google-genai. Cài bằng: pip install google-genai",
                status_code=500,
                error_code="MISSING_GOOGLE_GENAI",
            ) from exc

        return genai.Client(api_key=self.settings.gemini_api_key)

    def _call_model(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        response_schema: Optional[dict[str, object]] = None,
    ) -> str:
        """Gọi Gemini model và trả về text response.

        Args:
            prompt: Prompt người dùng.
            system_prompt: Prompt hệ thống.
            response_schema: JSON schema mong muốn cho response.

        Returns:
            str: Nội dung text từ model.

        Raises:
            CustomException: Khi response rỗng.
        """
        from google.genai import types

        config_kwargs: dict[str, object] = {
            "temperature": self.settings.llm_temperature,
            "max_output_tokens": self.settings.llm_max_output_tokens,
            "response_mime_type": "application/json",
        }
        if system_prompt:
            config_kwargs["system_instruction"] = system_prompt
        if response_schema:
            config_kwargs["response_schema"] = response_schema

        config = types.GenerateContentConfig(**config_kwargs)
        response = self._client.models.generate_content(
            model=self.settings.llm_model,
            contents=prompt,
            config=config,
        )
        text = getattr(response, "text", None)
        if not text:
            raise CustomException(
                message="Gemini trả về response rỗng.",
                status_code=502,
                error_code="EMPTY_GEMINI_RESPONSE",
            )
        return text


class OpenAIClient(BaseLLMClient):
    """Client gọi OpenAI hoặc API tương thích OpenAI."""

    provider_name = "OpenAI"

    def __init__(self, settings: Optional[Settings] = None) -> None:
        """Khởi tạo OpenAI client.

        Args:
            settings: Cấu hình hệ thống. Nếu không truyền, dùng `get_settings()`.
        """
        super().__init__(
            settings=settings,
            logger_name="openai_client",
            log_filename="openai_client.log",
        )

    def _validate_settings(self) -> None:
        """Kiểm tra cấu hình bắt buộc trước khi gọi API.

        Raises:
            CustomException: Khi thiếu OpenAI API key.
        """
        if not self.settings.openai_api_key:
            raise CustomException(
                message="Thiếu OPENAI_API_KEY trong cấu hình.",
                status_code=500,
                error_code="MISSING_OPENAI_API_KEY",
            )

    def _create_client(self) -> object:
        """Tạo OpenAI SDK client.

        Returns:
            object: Đối tượng client của `openai`.

        Raises:
            CustomException: Khi chưa cài dependency `openai`.
        """
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise CustomException(
                message="Chưa cài dependency openai. Cài bằng: pip install openai",
                status_code=500,
                error_code="MISSING_OPENAI_SDK",
            ) from exc

        kwargs: dict[str, object] = {
            "api_key": self.settings.openai_api_key,
            "timeout": self.settings.llm_timeout_seconds,
        }
        if self.settings.openai_base_url:
            kwargs["base_url"] = self.settings.openai_base_url
        return OpenAI(**kwargs)

    def _call_model(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        response_schema: Optional[dict[str, object]] = None,
    ) -> str:
        """Gọi OpenAI model và trả về text response.

        Args:
            prompt: Prompt người dùng.
            system_prompt: Prompt hệ thống.
            response_schema: JSON schema mong muốn cho response. Hiện dùng JSON
                object mode để tương thích nhiều provider.

        Returns:
            str: Nội dung text từ model.

        Raises:
            CustomException: Khi response rỗng.
        """
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        request_kwargs: dict[str, object] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
        if _is_reasoning_model(model=self.settings.llm_model):
            request_kwargs["max_completion_tokens"] = (
                self.settings.llm_max_output_tokens
            )
        else:
            request_kwargs["max_tokens"] = self.settings.llm_max_output_tokens
            request_kwargs["temperature"] = self.settings.llm_temperature

        response = self._client.chat.completions.create(**request_kwargs)
        text = response.choices[0].message.content
        if not text:
            raise CustomException(
                message="OpenAI trả về response rỗng.",
                status_code=502,
                error_code="EMPTY_OPENAI_RESPONSE",
            )
        return text


def create_llm_client(settings: Optional[Settings] = None) -> BaseLLMClient:
    """Tạo LLM client theo cấu hình provider.

    Args:
        settings: Cấu hình hệ thống. Nếu không truyền, dùng `get_settings()`.

    Returns:
        BaseLLMClient: Client tương ứng với provider.

    Raises:
        CustomException: Khi provider không được hỗ trợ.
    """
    resolved_settings = settings or get_settings()
    if resolved_settings.llm_provider == "openai":
        return OpenAIClient(settings=resolved_settings)
    if resolved_settings.llm_provider == "gemini":
        return GeminiClient(settings=resolved_settings)
    raise CustomException(
        message=f"Provider không được hỗ trợ: {resolved_settings.llm_provider}",
        status_code=500,
        error_code="UNSUPPORTED_LLM_PROVIDER",
    )


def _is_reasoning_model(model: str) -> bool:
    """Kiểm tra model có dùng tham số reasoning hay không.

    Args:
        model: Tên model.

    Returns:
        bool: True nếu model thuộc nhóm reasoning mới.
    """
    normalized = model.strip().lower()
    reasoning_prefixes = ("gpt-5", "gpt-6", "o1", "o3", "o4", "o5")
    return normalized.startswith(reasoning_prefixes)


def _non_retryable_error(exc: Exception) -> Optional[tuple[int, str, str]]:
    """Xác định lỗi không nên retry.

    Args:
        exc: Exception do SDK trả về.

    Returns:
        Optional[tuple[int, str, str]]: Status code, error code và message.
    """
    message = str(exc)
    lowered = message.lower()
    if "error code: 401" in lowered or "invalid_api_key" in lowered:
        return (
            401,
            "LLM_AUTH_FAILED",
            "API key không hợp lệ hoặc đã hết hạn. Cập nhật key và chạy lại.",
        )
    if "error code: 403" in lowered or "permission" in lowered:
        return (
            403,
            "LLM_PERMISSION_DENIED",
            "API key không có quyền dùng model hoặc endpoint này.",
        )
    if "error code: 404" in lowered or "model_not_found" in lowered:
        return (
            404,
            "LLM_MODEL_NOT_FOUND",
            "Model không tồn tại hoặc API key không có quyền dùng model này.",
        )
    if "error code: 400" in lowered or "unsupported_parameter" in lowered:
        return (
            400,
            "LLM_BAD_REQUEST",
            f"Request không hợp lệ với model/provider: {message[:500]}",
        )
    return None


def _extract_retry_delay_seconds(exc: Exception) -> Optional[float]:
    """Trích thời gian retry từ thông báo lỗi LLM.

    Args:
        exc: Exception do SDK trả về.

    Returns:
        Optional[float]: Số giây cần chờ, hoặc None nếu không tìm thấy.
    """
    match = RETRY_DELAY_PATTERN.search(str(exc))
    if match is None:
        return None
    return float(match.group(1))


def _is_daily_quota_error(exc: Exception) -> bool:
    """Kiểm tra lỗi 429 có phải do hết quota ngày hay không.

    Args:
        exc: Exception do SDK trả về.

    Returns:
        bool: True nếu là lỗi hết quota ngày.
    """
    message = str(exc).lower()
    return (
        "per day limit exceeded" in message
        or "generate_requests_per_day" in message
        or "perday" in message
        or "insufficient_quota" in message
        or "no credits remaining" in message
        or "add credits" in message
    )


def _rate_limit_wait_seconds(
    exc: Exception,
    max_wait: float,
) -> Optional[float]:
    """Lấy thời gian chờ từ lỗi giới hạn tần suất của LLM.

    Args:
        exc: Exception do SDK trả về.
        max_wait: Thời gian chờ tối đa.

    Returns:
        Optional[float]: Số giây cần chờ, hoặc None nếu không phải lỗi 429.
    """
    message = str(exc)
    if "429" not in message and "RESOURCE_EXHAUSTED" not in message:
        return None
    retry_delay = _extract_retry_delay_seconds(exc=exc)
    if retry_delay is None:
        return min(30.0, max_wait)
    return min(retry_delay + 1.0, max_wait)


def _response_snippet(response_text: str, limit: int = 500) -> str:
    """Lấy một đoạn response để phục vụ log lỗi.

    Args:
        response_text: Response gốc.
        limit: Số ký tự tối đa.

    Returns:
        str: Đoạn response đã rút gọn.
    """
    cleaned = response_text.strip().replace("\n", " ")
    return cleaned[:limit]
