"""Validator cho output sinh answer có kiểm chứng."""

from typing import Any

from src.generation.citation_utils import (
    extract_citation_ids,
    validate_citation_syntax,
)

ANSWER_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}


def validate_answer_output(parsed: dict[str, Any], row: dict[str, Any]) -> list[str]:
    """Kiểm tra answer của LLM.

    Args:
        parsed: Output JSON từ LLM.
        row: Row scenario gốc.

    Returns:
        list[str]: Danh sách lỗi; rỗng nếu hợp lệ.
    """
    if not isinstance(parsed, dict):
        return ["Output answer phải là object JSON."]

    answer = parsed.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        return ["Answer rỗng hoặc không phải string."]
    answer = answer.strip()

    errors: list[str] = []
    errors.extend(validate_citation_syntax(answer=answer))

    cited_ids = extract_citation_ids(answer=answer)
    if not cited_ids:
        errors.append("Answer không có citation [n].")

    allowed_ids = {
        int(law.get("citation_id"))
        for law in row.get("relevant_laws", [])
        if isinstance(law.get("citation_id"), int)
    }
    invalid_ids = [
        citation_id for citation_id in cited_ids if citation_id not in allowed_ids
    ]
    if invalid_ids:
        errors.append(f"Answer citation không hợp lệ: {invalid_ids}")

    return errors


def validate_answer_row(row: dict[str, Any]) -> list[str]:
    """Kiểm tra một row output đã sinh answer có kiểm chứng.

    Args:
        row: Row output trong answers_with_verification.jsonl.

    Returns:
        list[str]: Danh sách lỗi; rỗng nếu hợp lệ.
    """
    errors: list[str] = []
    answers = row.get("answers")
    if not isinstance(answers, dict):
        return ["Row thiếu object answers."]
    answer = answers.get("with_verification")
    if not isinstance(answer, str) or not answer.strip():
        return ["Row không có answers.with_verification."]

    errors.extend(
        validate_answer_output(parsed={"answer": answer}, row=row),
    )

    verification = row.get("verification")
    if not isinstance(verification, dict):
        errors.append("Row thiếu object verification.")
        return errors
    results = verification.get("results")
    if not isinstance(results, list) or not results:
        errors.append("verification.results rỗng.")
        return errors
    non_verified_ids = [
        str(result.get("rule_id"))
        for result in results
        if isinstance(result, dict) and result.get("rule_status") != "VERIFIED"
    ]
    if non_verified_ids:
        errors.append(
            f"verification.results chứa rule chưa VERIFIED: {non_verified_ids}"
        )

    rendered = verification.get("rendered")
    if not isinstance(rendered, dict):
        errors.append("verification thiếu rendered.")
    else:
        if not rendered.get("verified_facts"):
            errors.append("verification.rendered thiếu verified_facts.")
        if not rendered.get("rule_verification"):
            errors.append("verification.rendered thiếu rule_verification.")

    return errors
