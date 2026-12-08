"""LLM judge đánh giá chất lượng QA theo contract.

Module này gọi LLM để kiểm tra tính đúng, đủ, grounding và citation của từng
QA row đã vượt qua validator tất định.
"""

import json
from typing import Optional

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.llm_client import BaseLLMClient, create_llm_client
from src.generation.models import JudgeResult, QAItem
from src.utils.logger import setup_logger

JUDGE_SYSTEM_PROMPT = (
    "Bạn là giám khảo dữ liệu Legal QA tiếng Việt. Hãy đánh giá QA row theo "
    "FORMAT_GENARATED_QA.md. Chỉ dựa trên legal_context được cung cấp; không dùng "
    "kiến thức pháp luật ngoài context và không tự thêm tình tiết.\n"
    "Tiêu chí: qa_type đúng mục đích; câu hỏi trả lời được trong context; answer "
    "đúng và đủ; mọi nhận định pháp lý có căn cứ; citation hỗ trợ đúng nhận định; "
    "answer nhắc lại nội dung quy định; điều kiện và ngoại lệ được xử lý; không có "
    "tình tiết hoặc kết luận không được context hỗ trợ.\n"
    "Chỉ trả JSON đúng schema, verdict là PASS hoặc FAIL."
)

JUDGE_RESPONSE_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "qa_type_correct": {"type": "boolean"},
        "question_answerable": {"type": "boolean"},
        "answer_correct": {"type": "boolean"},
        "answer_complete": {"type": "boolean"},
        "legal_grounding": {"type": "boolean"},
        "citations_support_claims": {"type": "boolean"},
        "restates_legal_content": {"type": "boolean"},
        "exceptions_handled": {"type": "boolean"},
        "unsupported_legal_claims": {
            "type": "array",
            "items": {"type": "string"},
        },
        "unsupported_scenario_details": {
            "type": "array",
            "items": {"type": "string"},
        },
        "issues": {"type": "array", "items": {"type": "string"}},
        "verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
    },
    "required": [
        "qa_type_correct",
        "question_answerable",
        "answer_correct",
        "answer_complete",
        "legal_grounding",
        "citations_support_claims",
        "restates_legal_content",
        "exceptions_handled",
        "unsupported_legal_claims",
        "unsupported_scenario_details",
        "issues",
        "verdict",
    ],
}


class QAJudge:
    """Đánh giá QA row bằng LLM theo rubric contract."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[BaseLLMClient] = None,
    ) -> None:
        """Khởi tạo judge.

        Args:
            settings: Cấu hình hệ thống.
            llm_client: Client LLM. Nếu không truyền, tạo theo provider trong cấu hình.
        """
        self.settings = settings or get_settings()
        self._llm_client = llm_client
        self.logger = setup_logger(name="qa_judge", filename="qa_judge.log")

    def judge(self, row: QAItem) -> JudgeResult:
        """Đánh giá một QA row.

        Args:
            row: QA row cần đánh giá.

        Returns:
            JudgeResult: Kết quả judge.

        Raises:
            CustomException: Khi LLM trả response không đúng cấu trúc.
        """
        prompt = self._build_prompt(row=row)
        response = self._get_llm_client().generate_json(
            prompt=prompt,
            system_prompt=JUDGE_SYSTEM_PROMPT,
            response_schema=JUDGE_RESPONSE_SCHEMA,
        )
        try:
            result = JudgeResult.model_validate(response)
        except Exception as exc:
            raise CustomException(
                message=f"Judge trả JSON không hợp lệ: {exc}",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            ) from exc
        return result

    def _build_prompt(self, row: QAItem) -> str:
        """Tạo prompt judge từ QA row.

        Args:
            row: QA row.

        Returns:
            str: Prompt judge.
        """
        laws = [
            {
                "citation_id": law.citation_id,
                "citation": law.citation,
                "node_id": law.node_id,
                "content": law.content,
            }
            for law in row.relevant_laws
        ]
        payload = {
            "qa_type": row.qa_type,
            "question": row.question,
            "answer": row.answer,
            "legal_context": laws,
        }
        return (
            "Đánh giá QA row sau và trả JSON theo schema.\n"
            f"{json.dumps(payload, ensure_ascii=False)}"
        )

    def _get_llm_client(self) -> BaseLLMClient:
        """Lấy hoặc khởi tạo LLM client.

        Returns:
            BaseLLMClient: LLM client theo provider trong cấu hình.
        """
        if self._llm_client is None:
            self._llm_client = create_llm_client(settings=self.settings)
        return self._llm_client
