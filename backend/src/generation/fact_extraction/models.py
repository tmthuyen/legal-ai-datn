"""Schema và helper dựng row cho dataset fact extraction."""

from copy import deepcopy
from datetime import datetime
from typing import Any


def empty_rules() -> dict[str, Any]:
    """Tạo object rules rỗng.

    Returns:
        dict[str, Any]: Object rules với đầy đủ key.
    """
    return {
        "rule_ids": [],
        "rule_bundle": [],
        "predicate_specs": {},
    }


def empty_facts() -> dict[str, Any]:
    """Tạo object facts rỗng.

    Returns:
        dict[str, Any]: Object facts với đầy đủ key.
    """
    return {
        "values": {},
        "missing": [],
        "evidence": {},
    }


def empty_verification() -> dict[str, Any]:
    """Tạo object verification rỗng.

    Returns:
        dict[str, Any]: Object verification với đầy đủ key.
    """
    return {
        "results": [],
        "narrative": [],
    }


def build_content_row(source_row: dict[str, Any]) -> dict[str, Any]:
    """Dựng row content theo schema chung.

    Args:
        source_row: Row gốc từ dataset QA.

    Returns:
        dict[str, Any]: Row content đầy đủ key.
    """
    source_id = str(source_row.get("id", ""))
    return {
        "row_id": f"{source_id}:content",
        "source_id": source_id,
        "variant_index": 0,
        "row_type": None,
        "article_id": source_row.get("article_id"),
        "split": source_row.get("split"),
        "qa_type": "content",
        "category": source_row.get("category", ""),
        "source": source_row.get("source", "synthetic"),
        "question": source_row.get("question", ""),
        "answers": {
            "original": source_row.get("answer"),
            "with_verification": None,
        },
        "relevant_documents": deepcopy(source_row.get("relevant_documents", [])),
        "relevant_laws": deepcopy(source_row.get("relevant_laws", [])),
        "rules": empty_rules(),
        "facts": empty_facts(),
        "verification": empty_verification(),
        "generation_meta": {
            "source_generated_id": source_row.get("generated_id"),
            "created_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def build_scenario_row(
    source_row: dict[str, Any],
    rule_ids: list[str],
    rule_bundle: list[dict[str, Any]],
    predicate_specs: dict[str, Any],
) -> dict[str, Any]:
    """Dựng row scenario gốc theo schema chung.

    Args:
        source_row: Row gốc từ dataset QA.
        rule_ids: Danh sách rule id của article.
        rule_bundle: Full rule object.
        predicate_specs: Full catalog entry của predicate.

    Returns:
        dict[str, Any]: Row scenario gốc đầy đủ key.
    """
    source_id = str(source_row.get("id", ""))
    return {
        "row_id": f"{source_id}:original",
        "source_id": source_id,
        "variant_index": 0,
        "row_type": "original",
        "article_id": source_row.get("article_id"),
        "split": source_row.get("split"),
        "qa_type": "scenario",
        "category": source_row.get("category", ""),
        "source": source_row.get("source", "synthetic"),
        "question": source_row.get("question", ""),
        "answers": {
            "original": source_row.get("answer"),
            "with_verification": None,
        },
        "relevant_documents": deepcopy(source_row.get("relevant_documents", [])),
        "relevant_laws": deepcopy(source_row.get("relevant_laws", [])),
        "rules": {
            "rule_ids": list(rule_ids),
            "rule_bundle": deepcopy(rule_bundle),
            "predicate_specs": deepcopy(predicate_specs),
        },
        "facts": empty_facts(),
        "verification": empty_verification(),
        "generation_meta": {
            "source_generated_id": source_row.get("generated_id"),
            "created_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def build_variant_row(
    original_row: dict[str, Any],
    variant_index: int,
    question: str,
    facts: dict[str, Any],
    mutation: dict[str, Any],
) -> dict[str, Any]:
    """Dựng row biến thể từ row gốc.

    Args:
        original_row: Row scenario gốc.
        variant_index: Chỉ số biến thể, bắt đầu từ 1.
        question: Tình huống biến thể.
        facts: Object facts đã validate.
        mutation: Mô tả thay đổi dữ kiện.

    Returns:
        dict[str, Any]: Row biến thể đầy đủ key.
    """
    row = deepcopy(original_row)
    row["row_id"] = f"{original_row['source_id']}:variant:{variant_index}"
    row["variant_index"] = variant_index
    row["row_type"] = "variant"
    row["question"] = question
    row["answers"] = {"original": None, "with_verification": None}
    row["facts"] = deepcopy(facts)
    row["verification"] = empty_verification()
    row["generation_meta"] = {
        **deepcopy(original_row.get("generation_meta", {})),
        "mutation": deepcopy(mutation),
    }
    return row
