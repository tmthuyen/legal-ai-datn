import json
from abc import ABC, abstractmethod

from gradio_client import Client
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from src.api.api_schemas import ConfigData
from src.common.custom_exception import CustomException
from src.common.setting_config import get_settings
from src.rag.rag_run_store import RAGRunStore
from src.rag.repositories import RagRepository
from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.reasoning.fact_extractor import FactExtractionError
from src.reasoning.rule_service import RuleService
from src.retrieval.retrieval_service import RetrievalService
from src.retrieval.retrieval_util import RetrievalUtil
from src.utils.dict_util import DictUtil
from src.utils.logger import setup_logger
from src.utils.time_util import TimeUtil

logger = setup_logger(name="rag_service")
settings = get_settings()


class BaseLegalLLMService(ABC):
    def __init__(self, **kwargs):

        logger.info(f"Initializing Legal LLM Service...")

    @abstractmethod
    def generate_answer(
        self,
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="text",
        **kwargs,
    ) -> dict:
        """Sinh answer

        Args:
            task_id (str): ID task cần thực hiện.
            messages (list[dict]): Danh sách các message cần gửi đến API.
            params (dict, optional): Các tham số bổ sung cho cuộc gọi API. Defaults to {}.
            output_format (str, optional): Định dạng output mong muốn. Defaults to "text".

        Raises:
            NotImplementedError:

        Returns:
            dict: Dictionary kết quả gồm:
                - output (str): Nội dung câu trả lời đã trích xuất.
                - response (dict): Response gốc trả về từ API.
        """

        logger.info(
            f"[{self.__class__.__name__}] Calling Legal API with task_id: {task_id}, messages: {json.dumps(messages, ensure_ascii=False)}, params: {params}, output_format: {output_format}"
        )

        logger.debug(f"[{self.__class__.__name__}] Kwargs received: {kwargs}")

    @abstractmethod
    def extract_facts(
        self,
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="json",
        **kwargs,
    ) -> dict:
        """Trích facts

        Args:
            task_id (str): ID task cần thực hiện.
            messages (list[dict]): Danh sách các message cần gửi đến API.
            params (dict, optional): Các tham số bổ sung cho cuộc gọi API. Defaults to {}.
            output_format (str, optional): Định dạng output mong muốn. Defaults to "json".

        Raises:
            NotImplementedError:

        Returns:
            dict: Dictionary kết quả gồm:
                - output (dict): Nội dung facts đã trích xuất.
                - response (dict): Response gốc trả về từ API.
        """

        logger.info(
            f"[{self.__class__.__name__}] Calling Legal API with task_id: {task_id}, messages: {json.dumps(messages, ensure_ascii=False)}, params: {params}, output_format: {output_format}"
        )

        logger.debug(f"[{self.__class__.__name__}] Kwargs received: {kwargs}")


class LegalGradioProviderService(BaseLegalLLMService):
    def __init__(self, endpoint_url: str):
        self._client = Client(endpoint_url)

    def extract_facts(
        self,
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="json",
        **kwargs,
    ) -> dict:
        """Sử dụng Gradio client để gọi API trích xuất facts từ mô hình pháp lý.
        Kế thừa các tham số và return values từ :meth:`BaseLegalLLMService.extract_facts`.

        Args:
            api_name (str): Tên API cần gọi trên Gradio service.
        Raises:
            CustomException: _description_

        Returns:
            dict: _description_
        """
        func_name = self.generate_answer.__name__
        start_time = TimeUtil.start_time(func_name=func_name)

        super().extract_facts(
            task_id=task_id,
            messages=messages,
            params=params,
            output_format=output_format,
            **kwargs,
        )

        api_name = kwargs.get("api_name")

        if not api_name:
            raise CustomException(
                message="Missing 'api_name' for Gradio service.",
                status_code=500,
            )

        payload = {
            "task_id": str(task_id),
            "messages": messages,
            "extras": {
                "params": params or {},
                "output_format": output_format,
            },
        }

        response = self._client.predict(
            payload=json.dumps(payload, ensure_ascii=False),
            api_name=api_name,
        )

        if not DictUtil.check_required_keys_with_nested(
            data=response,
            required_keys=["result", "success", "message"],
            nested_keys={"result": ["output"]},
        ):
            raise CustomException(
                message=f"Invalid response structure from Gradio service: {response}",
                status_code=500,
            )

        success = response.get("success", False)
        message = response.get("message", "")
        if not success:
            err = response.get("error", None)
            logger.error(
                f"Gradio service returned an error for task_id={task_id} message={message} error={err}"
            )
            raise CustomException(
                message=f"Failed to extract facts",
                status_code=400,
            )

        raw_output = response["result"]["output"]
        response["raw_content"] = raw_output

        # nếu là str thì parse sang dict
        output = raw_output
        if isinstance(raw_output, str):
            try:
                output = json.loads(raw_output)
            except json.JSONDecodeError as e:
                logger.error(
                    f"Failed to parse output from Gradio service: {raw_output}. Error: {str(e)}"
                )
                raise CustomException(
                    message=f"Lỗi khi trích xuất facts",
                    status_code=500,
                )
        elif not isinstance(raw_output, dict):
            logger.error(
                f"Unexpected raw_output type from Gradio service: {type(raw_output)}. Expected str or dict."
            )
            raise CustomException(
                message=f"Lỗi khi trích xuất facts",
                status_code=400,
            )

        # nếu là dict thì giữ nguyên

        TimeUtil.end_time(func_name=func_name, start_time=start_time)

        return {
            "output": output,
            "response": response,
        }

    def generate_answer(
        self,
        task_id: str,
        messages: list[dict],
        params: dict = {
            "temperature": 0.2,
            "max_new_tokens": 512,
            "top_p": 0.9,
            "repetition_penalty": 1.0,
        },
        output_format="text",
        **kwargs,
    ) -> dict:
        """Sinh response từ mô hình pháp lý dựa trên task_id và messages trên gradio

        Kế thừa các tham số và return values từ :meth:`BaseLegalLLMService.generate_answer`.

        Args:
            api_name (str): Tên API cần gọi trên Gradio service.

        Returns:
            dict: Kết quả sinh response và response gốc từ API.
        """
        func_name = self.generate_answer.__name__
        start_time = TimeUtil.start_time(
            func_name=func_name,
        )

        super().generate_answer(
            task_id=str(task_id),
            messages=messages,
            params=params,
            output_format=output_format,
            **kwargs,
        )

        api_name = kwargs.get("api_name", None)

        if not api_name:
            raise CustomException(
                message="Missing 'api_name' for Gradio service.",
                status_code=500,
            )

        payload = {
            "task_id": str(task_id),
            "messages": messages,
            "extras": {
                "params": params or {},
                "output_format": output_format,
            },
        }

        response = self._client.predict(
            payload=json.dumps(payload, ensure_ascii=False),
            api_name=api_name,
        )

        TimeUtil.end_time(func_name=func_name, start_time=start_time)

        return {
            "output": response["result"]["output"],
            "response": response,
        }


class LegalLlamaOpenAIProviderService(BaseLegalLLMService):
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://localhost:8085/v1",
        model_name: str = "Qwen3-4b-Instruct-2507-Legal",
    ):
        logger.info("Initializing Legal Llama (OpenAI) Service...")
        self.api_key = api_key
        self.base_url = base_url
        self.model_name = model_name
        self._client = self._create_client()

        logger.info(
            f"Legal Llama Service initialized with model: {model_name} and base_url: {base_url}"
        )

    def generate_answer(
        self,
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="text",
        stream: bool = False,
        **kwargs,
    ) -> dict:
        func_name = self.generate_answer.__name__
        start_time = TimeUtil.start_time(func_name=func_name)

        kwargs.setdefault("stream", stream)

        super().generate_answer(
            task_id=task_id,
            messages=messages,
            params=params,
            output_format=output_format,
            **kwargs,
        )

        logger.debug(f"Stream mode: {stream}")

        response = self._create_chat_completion(
            messages=messages,
            stream=stream,
            params=params,
        )

        output = response.choices[0].message.content

        output = output.strip() if output else ""

        logger.info(f"Length of full answer: {len(output.split())} words")

        elapsed_time = TimeUtil.end_time(
            func_name=func_name,
            start_time=start_time,
        )

        return {
            "output": output,
            "response": {"output": output, "latency": elapsed_time},
        }

    def extract_facts(
        self,
        response_model: type[BaseModel],
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="json",
        **kwargs,
    ) -> dict:

        func_name = self.extract_facts.__name__
        start_time = TimeUtil.start_time(func_name=func_name)
        super().extract_facts(
            task_id=task_id,
            messages=messages,
            params=params,
            output_format=output_format,
            **kwargs,
        )

        completion = self._parse_chat_completion(
            messages=messages,
            response_model=response_model,
            params=params,
        )
        message = completion.choices[0].message
        raw_content = message.content
        parsed = message.parsed

        elapsed_time = TimeUtil.end_time(
            func_name=func_name,
            start_time=start_time,
        )

        return {
            "output": parsed.model_dump(),
            "response": {
                "output": parsed,
                "raw_content": raw_content,
                "latency": elapsed_time,
            },
        }

    def _create_client(
        self,
    ) -> OpenAI:
        """
        Tạo một client OpenAI với base_url và api_key được cung cấp.
        """
        client = OpenAI(base_url=self.base_url, api_key=self.api_key)
        logger.info(f"OpenAI client created with base_url: {self.base_url}")
        return client

    def _create_chat_completion(
        self,
        messages: list[dict[str, str]],
        stream: bool = False,
        params: dict = None,
        response_format: dict | None = None,
    ):
        """Tạo một chat completion với các tin nhắn được cung cấp.

        Args:
            messages: Danh sách message system/user.
            stream: Bật/tắt streaming.
            params: Tham số bổ sung cho request.
            response_format: Cấu hình format response, ví dụ json_object.

        Returns:
            Response của OpenAI-compatible client.
        """
        if params is None:
            params = {}
        if response_format is not None:
            params = {**params, "response_format": response_format}

        logger.info(f"Creating chat completion: stream={stream} and params: {params}")
        return self._client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            stream=stream,
            **params,
        )

    def _parse_chat_completion(
        self,
        messages: list[dict[str, str]],
        response_model: type[BaseModel],
        params: dict | None = None,
    ):
        """Gọi chat completion với Pydantic response model.

        Args:
            messages: Danh sách message system/user.
            response_model: Pydantic model dùng làm JSON schema.
            params: Tham số bổ sung cho request.

        Returns:
            Response đã được SDK parse và validate theo ``response_model``.
        """
        if params is None:
            params = {}

        logger.info(
            f"Creating parsed chat completion: model={response_model.__name__}, "
            f"params={params}"
        )
        return self._client.chat.completions.parse(
            model=self.model_name,
            messages=messages,
            response_format=response_model,
            **params,
        )


REASONING_MODEL_PREFIXES = ("gpt-5", "gpt-6", "o1", "o3", "o4", "o5")

TEXT_ALLOWED_PARAMS = {
    "temperature",
    "top_p",
    "max_tokens",
    "frequency_penalty",
    "presence_penalty",
    "stop",
    "seed",
}

REASONING_ALLOWED_PARAMS = {
    "max_completion_tokens",
    "reasoning_effort",
}


def _is_reasoning_model(model_name: str) -> bool:
    name = (model_name or "").lower()
    return any(name.startswith(prefix) for prefix in REASONING_MODEL_PREFIXES)


def _normalize_openai_params(params: dict | None, model_name: str) -> dict:
    raw = dict(params or {})

    extra = raw.pop("extra_body", None)
    if isinstance(extra, dict):
        for key, value in extra.items():
            raw.setdefault(key, value)

    max_output_tokens = raw.pop("max_completion_tokens", None)
    if max_output_tokens is None:
        max_output_tokens = raw.pop("max_tokens", None)
    if max_output_tokens is None:
        max_output_tokens = raw.pop("max_new_tokens", None)

    repeat_penalty = raw.pop("repeat_penalty", None)
    if "frequency_penalty" not in raw and repeat_penalty is not None:
        raw["frequency_penalty"] = max(
            -2.0,
            min(2.0, float(repeat_penalty) - 1.0),
        )

    for key in (
        "top_k",
        "min_p",
        "cache_prompt",
        "task_id",
        "output_format",
        "api_name",
        "stream",
        "response_format",
    ):
        raw.pop(key, None)

    if _is_reasoning_model(model_name=model_name):
        raw.pop("temperature", None)
        raw.pop("top_p", None)
        raw.pop("frequency_penalty", None)
        raw.pop("presence_penalty", None)
        if max_output_tokens is not None:
            raw["max_completion_tokens"] = int(max_output_tokens)
        allowed = REASONING_ALLOWED_PARAMS
    else:
        if max_output_tokens is not None:
            raw["max_tokens"] = int(max_output_tokens)
        allowed = TEXT_ALLOWED_PARAMS

    return {
        key: value for key, value in raw.items() if key in allowed and value is not None
    }


class LegalGPTProviderService(BaseLegalLLMService):
    def __init__(self, api_key: str, model_name: str, base_url: str):
        logger.info("Initializing Legal GPT (OpenAI) Service...")
        self.api_key = api_key
        self.model_name = model_name
        self.base_url = base_url or None

        client_kwargs = {"api_key": api_key}
        if self.base_url:
            client_kwargs["base_url"] = self.base_url
        self._client = OpenAI(**client_kwargs)

        logger.info(
            f"Legal GPT Service initialized with model: {model_name} and base_url: {self.base_url}"
        )

    def generate_answer(
        self,
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="text",
        stream: bool = False,
        **kwargs,
    ) -> dict:
        func_name = self.generate_answer.__name__
        start_time = TimeUtil.start_time(func_name=func_name)

        super().generate_answer(
            task_id=task_id,
            messages=messages,
            params=params,
            output_format=output_format,
            **kwargs,
        )

        request_params = _normalize_openai_params(
            params=params,
            model_name=self.model_name,
        )

        logger.info(
            f"Creating GPT chat completion: stream={stream} and params={request_params}"
        )

        response = self._client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            stream=stream,
            **request_params,
        )

        output = response.choices[0].message.content
        output = output.strip() if output else ""

        elapsed_time = TimeUtil.end_time(
            func_name=func_name,
            start_time=start_time,
        )

        return {
            "output": output,
            "response": {"output": output, "latency": elapsed_time},
        }

    def extract_facts(
        self,
        response_model: type[BaseModel],
        task_id: str,
        messages: list[dict],
        params: dict = {},
        output_format="json",
        **kwargs,
    ) -> dict:
        func_name = self.extract_facts.__name__
        start_time = TimeUtil.start_time(func_name=func_name)

        super().extract_facts(
            task_id=task_id,
            messages=messages,
            params=params,
            output_format=output_format,
            **kwargs,
        )

        request_params = _normalize_openai_params(
            params=params,
            model_name=self.model_name,
        )

        logger.info(
            f"Creating GPT parsed chat completion: model={response_model.__name__}, params={request_params}"
        )

        completion = self._client.chat.completions.parse(
            model=self.model_name,
            messages=messages,
            response_format=response_model,
            **request_params,
        )

        message = completion.choices[0].message
        parsed = message.parsed
        if parsed is None:
            raise CustomException("GPT returned empty parsed output.")

        elapsed_time = TimeUtil.end_time(
            func_name=func_name,
            start_time=start_time,
        )

        return {
            "output": parsed.model_dump(),
            "response": {
                "output": parsed.model_dump(),
                "raw_content": message.content,
                "latency": elapsed_time,
            },
        }


class LegalLLMFactory:

    @staticmethod
    def create_service(legal_llm_type: str, **kwargs) -> BaseLegalLLMService:
        if legal_llm_type == "legal_gradio":
            endpoint_url = kwargs.get("endpoint_url")
            if not endpoint_url:
                raise CustomException("Missing 'endpoint_url' for Gradio service.")
            return LegalGradioProviderService(endpoint_url=endpoint_url)
        elif legal_llm_type == "legal_llama":
            api_key = kwargs.get("api_key") or settings.legal_api_key
            model_name = kwargs.get("model_name") or settings.legal_model_name
            base_url = kwargs.get("base_url") or settings.legal_base_url
            if not api_key:
                raise CustomException("Missing 'api_key' for Legal Llama service.")
            return LegalLlamaOpenAIProviderService(
                api_key=api_key, model_name=model_name, base_url=base_url
            )
        elif legal_llm_type == "legal_gpt":
            api_key = kwargs.get("api_key") or settings.legal_api_key
            model_name = kwargs.get("model_name") or settings.legal_model_name
            base_url = kwargs.get("base_url") or settings.legal_base_url
            if not api_key:
                raise CustomException("Missing 'api_key' for Legal GPT service.")
            return LegalGPTProviderService(
                api_key=api_key, model_name=model_name, base_url=base_url
            )
        else:
            raise CustomException(f"Unknown service type: {legal_llm_type}")
