"""LLM judge đánh giá answer có kiểm chứng."""

import json
from typing import Any, Optional

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.llm_client import BaseLLMClient, create_llm_client
from src.utils.logger import setup_logger

JUDGE_SYSTEM_PROMPT = (
    "Bạn là giám khảo đánh giá câu trả lời pháp lý tiếng Việt có kết quả kiểm chứng. "
    "Chỉ dựa trên question, legal_context, verified_facts, rule_verification và answer "
    "được cung cấp; không dùng kiến thức ngoài ngữ cảnh và không tự thêm tình tiết. "
    "Tiêu chí: answer trả lời đúng và đủ câu hỏi; nhất quán với kết quả kiểm chứng; "
    "mọi nhận định pháp lý có citation hỗ trợ; không bịa căn cứ hoặc dữ kiện. "
    "Chỉ trả JSON đúng schema, verdict là PASS hoặc FAIL."
)

JUDGE_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "answer_correct": {"type": "boolean"},
        "answer_complete": {"type": "boolean"},
        "respects_verification": {"type": "boolean"},
        "citations_support_claims": {"type": "boolean"},
        "issues": {"type": "array", "items": {"type": "string"}},
        "verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
    },
    "required": [
        "answer_correct",
        "answer_complete",
        "respects_verification",
        "citations_support_claims",
        "issues",
        "verdict",
    ],
}


class AnswerWithVerificationJudge:
    """Đánh giá answer có kiểm chứng bằng LLM."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[BaseLLMClient] = None,
    ) -> None:
        """Khởi tạo judge.

        Args:
            settings: Cấu hình hệ thống.
            llm_client: Client LLM; mặc định tạo theo cấu hình.
        """
        self.settings = settings or get_settings()
        self._llm_client = llm_client
        self.logger = setup_logger(
            name="answer_verification_judge",
            filename="answer_verification_judge.log",
        )

    def judge(self, row: dict[str, Any]) -> dict[str, Any]:
        """Đánh giá một row đã sinh answer có kiểm chứng.

        Args:
            row: Row output có answers.with_verification và rendered verification.

        Returns:
            dict[str, Any]: Kết quả judge gồm verdict PASS/FAIL và issues.

        Raises:
            CustomException: Khi LLM trả response không đúng cấu trúc.
        """
        prompt = self._build_prompt(row=row)
        response = self._get_llm_client().generate_json(
            prompt=prompt,
            system_prompt=JUDGE_SYSTEM_PROMPT,
            response_schema=JUDGE_RESPONSE_SCHEMA,
        )
        if not isinstance(response, dict) or not isinstance(
            response.get("issues"), list
        ):
            raise CustomException(
                message="Judge trả JSON không hợp lệ.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        verdict = "PASS" if str(response.get("verdict")) == "PASS" else "FAIL"
        return {
            "answer_correct": bool(response.get("answer_correct")),
            "answer_complete": bool(response.get("answer_complete")),
            "respects_verification": bool(response.get("respects_verification")),
            "citations_support_claims": bool(response.get("citations_support_claims")),
            "issues": [str(item) for item in response.get("issues") or []],
            "verdict": verdict,
        }

    def _build_prompt(self, row: dict[str, Any]) -> str:
        """Tạo prompt judge từ row output.

        Args:
            row: Row output có answer và verification đã render.

        Returns:
            str: Prompt gửi LLM judge.
        """
        relevant_laws = [
            {
                "citation_id": law.get("citation_id"),
                "citation": law.get("citation"),
                "node_id": law.get("node_id"),
                "content": law.get("content"),
            }
            for law in row.get("relevant_laws") or []
            if isinstance(law, dict)
        ]
        rendered = (row.get("verification") or {}).get("rendered") or {}
        payload = {
            "question": row.get("question"),
            "legal_context": relevant_laws,
            "verified_facts": rendered.get("verified_facts"),
            "rule_verification": rendered.get("rule_verification"),
            "answer": (row.get("answers") or {}).get("with_verification"),
        }
        return (
            "Đánh giá answer có kiểm chứng sau và trả JSON theo schema.\n"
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
