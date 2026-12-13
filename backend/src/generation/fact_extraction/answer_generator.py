"""Sinh answer_with_verification từ kết quả kiểm chứng."""

from typing import Any, Callable

from src.generation.fact_extraction.llm_runner import LLMRunner
from src.generation.fact_extraction.prompt_builder import build_answer_messages
from src.generation.fact_extraction.validators import validate_answer_output
from src.utils.logger import setup_logger

logger = setup_logger("fact_extraction_answer", "fact_extraction_answer.log")

_ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
    "additionalProperties": False,
}


class AnswerGenerator:
    """Sinh answer có verification cho row gốc."""

    def __init__(self, runner: LLMRunner) -> None:
        """Khởi tạo generator.

        Args:
            runner: LLM runner dùng chung.
        """
        self.runner = runner

    def can_generate(self, row: dict[str, Any]) -> bool:
        """Kiểm tra row có đủ điều kiện sinh answer không.

        Args:
            row: Row scenario gốc.

        Returns:
            bool: True nếu có rules và verification results.
        """
        return bool(row["rules"]["rule_ids"]) and bool(row["verification"]["results"])

    def generate(
        self,
        row: dict[str, Any],
        max_attempts: int = 3,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> str | None:
        """Sinh answer_with_verification.

        Args:
            row: Row scenario gốc đã verify.
            max_attempts: Số lần thử tối đa.
            progress_callback: Callback log tiến trình.

        Returns:
            str | None: Answer mới hoặc None nếu không đủ điều kiện.
        """
        if not self.can_generate(row=row):
            return None

        messages = build_answer_messages(row=row)
        parsed = self.runner.run_json(
            call_type="answer_with_verification",
            source_id=row["source_id"],
            row_id=row["row_id"],
            messages=messages,
            validator=lambda output: validate_answer_output(
                parsed=output,
                row=row,
            ),
            max_attempts=max_attempts,
            response_schema=_ANSWER_SCHEMA,
            prompt_version="answer_with_verification_v1",
            progress_callback=progress_callback,
        )
        answer = str(parsed.get("answer", "")).strip()
        logger.info("Sinh answer_with_verification cho %s.", row["row_id"])
        return answer
