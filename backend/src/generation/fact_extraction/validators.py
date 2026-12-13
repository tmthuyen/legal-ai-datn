"""Validator cho output facts, biến thể và answer."""

import json
import re
from typing import Any

from src.generation.citation_utils import (
    extract_citation_ids,
    validate_citation_syntax,
)
from src.reasoning.fact_extractor import FactExtractionError, FactExtractor

_FORBIDDEN_PHRASES = ("rule_verification", "rule verification")
_RULE_ID_PATTERN = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+){2,}\b")


def _fact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hoá payload facts từ LLM.

    Args:
        payload: Object facts/missing_facts/evidence.

    Returns:
        dict[str, Any]: Payload đúng schema validator.
    """
    return {
        "facts": payload.get("facts", {}),
        "missing_facts": payload.get("missing_facts", []),
        "evidence": payload.get("evidence", {}),
    }


def _normalize_question(value: str) -> str:
    """Chuẩn hoá question để so trùng.

    Args:
        value: Nội dung question.

    Returns:
        str: Question đã chuẩn hoá.
    """
    return " ".join(value.casefold().split())


def _variant_key(values: dict[str, Any], question: str) -> tuple[str, str]:
    """Tạo key so trùng cho một biến thể.

    Args:
        values: Facts values.
        question: Question của biến thể.

    Returns:
        tuple[str, str]: Key gồm facts JSON và question chuẩn hoá.
    """
    return (
        json.dumps(values, sort_keys=True, ensure_ascii=False),
        _normalize_question(question),
    )


def _raise_on_grounding_drop(
    validated: dict[str, Any],
    label: str,
    retry_on_grounding: bool,
) -> None:
    """Raise lỗi grounding nếu được cấu hình retry.

    Args:
        validated: Kết quả FactExtractor đã validate.
        label: Nhãn original/variant để báo lỗi.
        retry_on_grounding: Có retry khi evidence bị loại hay không.

    Raises:
        FactExtractionError: Khi có fact bị loại và retry_on_grounding=True.
    """
    dropped = validated.get("grounding_dropped", [])
    if dropped and retry_on_grounding:
        raise FactExtractionError(
            f"{label} có evidence không hợp lệ: " + "; ".join(dropped)
        )


def validate_fact_variant_output(
    parsed: dict[str, Any],
    row: dict[str, Any],
    fact_extractor: FactExtractor,
    n_variants: int,
    retry_on_grounding: bool = False,
) -> dict[str, Any]:
    """Validate output facts gốc và danh sách biến thể.

    Args:
        parsed: Output JSON từ LLM.
        row: Row scenario gốc.
        fact_extractor: FactExtractor dùng để validate.
        n_variants: Số biến thể yêu cầu.
        retry_on_grounding: Có retry khi evidence bị loại hay không.

    Returns:
        dict[str, Any]: Facts gốc và variants đã chuẩn hoá.

    Raises:
        FactExtractionError: Khi output không hợp lệ.
    """
    if not isinstance(parsed, dict):
        raise FactExtractionError("Output phải là JSON object.")

    original_raw = parsed.get("original")
    if not isinstance(original_raw, dict):
        raise FactExtractionError("Output thiếu object original.")

    original = fact_extractor.validate_output_for_rules(
        output=_fact_payload(original_raw),
        rules=row["rules"]["rule_bundle"],
        input_text=row["question"],
    )
    _raise_on_grounding_drop(
        validated=original,
        label="original",
        retry_on_grounding=retry_on_grounding,
    )

    variants_raw = parsed.get("variants")
    if not isinstance(variants_raw, list) or not variants_raw:
        raise FactExtractionError("Output thiếu list variants.")

    original_values = original["facts"]
    original_key = _variant_key(values=original_values, question=row["question"])
    seen_variant_keys: set[tuple[str, str]] = {original_key}
    variants: list[dict[str, Any]] = []
    dropped_variants: list[dict[str, Any]] = []

    for index, item in enumerate(variants_raw, start=1):
        if not isinstance(item, dict):
            dropped_variants.append(
                {"variant_index": index, "reason": "không phải object"}
            )
            continue

        question = str(item.get("question", "")).strip()
        if not question:
            dropped_variants.append(
                {"variant_index": index, "reason": "thiếu question"}
            )
            continue

        try:
            validated = fact_extractor.validate_output_for_rules(
                output=_fact_payload(item),
                rules=row["rules"]["rule_bundle"],
                input_text=question,
            )
        except FactExtractionError as error:
            dropped_variants.append({"variant_index": index, "reason": str(error)})
            continue

        values = validated["facts"]
        variant_key = _variant_key(values=values, question=question)
        if variant_key in seen_variant_keys:
            dropped_variants.append(
                {
                    "variant_index": index,
                    "reason": "trùng cả facts và question với bản gốc/biến thể khác",
                }
            )
            continue

        mutation = item.get("mutation")
        if not isinstance(mutation, dict):
            dropped_variants.append(
                {"variant_index": index, "reason": "thiếu mutation"}
            )
            continue
        if values != original_values and not mutation:
            dropped_variants.append(
                {"variant_index": index, "reason": "đổi facts nhưng thiếu mutation"}
            )
            continue

        seen_variant_keys.add(variant_key)
        variants.append(
            {
                "variant_index": index,
                "question": question,
                "facts": {
                    "values": values,
                    "missing": validated["missing_facts"],
                    "evidence": validated["evidence"],
                },
                "mutation": mutation,
                "grounding_dropped": validated.get("grounding_dropped", []),
            }
        )

    if not variants:
        reasons = "; ".join(
            f"variant {item['variant_index']}: {item['reason']}"
            for item in dropped_variants
        )
        raise FactExtractionError(f"Không còn biến thể hợp lệ: {reasons}")

    return {
        "original": {
            "values": original["facts"],
            "missing": original["missing_facts"],
            "evidence": original["evidence"],
            "grounding_dropped": original.get("grounding_dropped", []),
        },
        "variants": variants,
        "dropped_variants": dropped_variants,
    }


def validate_answer_output(parsed: dict[str, Any], row: dict[str, Any]) -> list[str]:
    """Kiểm tra answer của LLM.

    Args:
        parsed: Output JSON từ LLM.
        row: Row scenario gốc.

    Returns:
        list[str]: Danh sách lỗi; rỗng nếu hợp lệ.
    """
    errors: list[str] = []
    if not isinstance(parsed, dict):
        return ["Output answer phải là object JSON."]

    answer = parsed.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        return ["Answer rỗng hoặc không phải string."]
    answer = answer.strip()

    lower_answer = answer.casefold()
    for phrase in _FORBIDDEN_PHRASES:
        if phrase in lower_answer:
            errors.append(f"Answer chứa cụm bị cấm: {phrase}")

    for rule_id in row["rules"]["rule_ids"]:
        if rule_id and rule_id in answer:
            errors.append(f"Answer chứa rule id: {rule_id}")

    if _RULE_ID_PATTERN.search(answer):
        errors.append("Answer chứa mã giống rule id.")

    for predicate in row["rules"]["predicate_specs"]:
        if predicate in answer:
            errors.append(f"Answer chứa predicate name: {predicate}")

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
