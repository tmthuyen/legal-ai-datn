"""Xây dựng prompt cho sinh facts, biến thể và answer."""

import json
from typing import Any

from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.reasoning.fact_extractor import FactExtractor


def build_fact_variant_messages(
    row: dict[str, Any],
    fact_extractor: FactExtractor,
    n_variants: int,
) -> list[dict[str, str]]:
    """Tạo messages để LLM trích facts và sinh biến thể.

    Args:
        row: Row scenario gốc.
        fact_extractor: FactExtractor dùng để tạo prompt nền.
        n_variants: Số biến thể cần sinh.

    Returns:
        list[dict[str, str]]: Messages system + user.
    """
    base_prompt = fact_extractor.build_prompt_for_rules(
        question=row["question"],
        rules=row["rules"]["rule_bundle"],
    )
    rule_bundle_text = json.dumps(
        row["rules"]["rule_bundle"],
        ensure_ascii=False,
        indent=2,
    )
    variant_instruction = f"""
RULE BUNDLE ĐẦY ĐỦ:
{rule_bundle_text}

NHIỆM VỤ BỔ SUNG
- Trích facts cho tình huống gốc. Dữ kiện không có trong tình huống phải đưa vào missing_facts, không tự suy diễn.
- Sinh đúng {n_variants} biến thể của tình huống gốc.
- Mỗi biến thể phải khác bản gốc và khác nhau giữa các biến thể.
- Có thể đổi dữ kiện hoặc đổi tình huống/diễn đạt; không được trùng cả facts và question.
- Ưu tiên đổi dữ kiện; nếu giữ facts, phải thay đổi tình huống.
- Biến thể phải đa dạng: thiếu dữ kiện, đủ dữ kiện, dư dữ kiện, đổi enum, đổi số, đổi boolean, contradiction.
- Giữ nguyên article và vấn đề pháp lý; chỉ thay đổi tình tiết/dữ kiện.
- Evidence phải là đoạn trích nguyên văn trong chính tình huống tương ứng.

OUTPUT JSON bắt buộc:
{{
  "original": {{
    "facts": {{"predicate.name": "value"}},
    "missing_facts": ["predicate.name"],
    "evidence": {{"predicate.name": "đoạn trích"}}
  }},
  "variants": [
    {{
      "variant_index": 1,
      "question": "tình huống biến thể",
      "facts": {{"predicate.name": "value"}},
      "missing_facts": ["predicate.name"],
      "evidence": {{"predicate.name": "đoạn trích"}},
      "mutation": {{
        "changed_predicates": ["predicate.name"],
        "before": {{"predicate.name": "value cũ"}},
        "after": {{"predicate.name": "value mới"}}
      }}
    }}
  ]
}}
""".strip()
    task_config = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
    messages = MessageBuilder.create_base_messages(
        system_prompt=task_config.system_prompt,
        user_prompt=f"{base_prompt}\n\n{variant_instruction}",
    )
    return messages


def _format_legal_context(relevant_laws: list[dict[str, Any]]) -> str:
    """Tạo legal context có citation cho prompt answer.

    Args:
        relevant_laws: Danh sách law node.

    Returns:
        str: Legal context dạng text.
    """
    blocks: list[str] = []
    for index, law in enumerate(relevant_laws, start=1):
        citation_id = law.get("citation_id", index)
        citation = law.get("citation", "")
        content = law.get("content", "")
        blocks.append(f"[{citation_id}] {citation}\n{content}")
    return "\n\n".join(blocks)


def _human_facts(row: dict[str, Any]) -> dict[str, Any]:
    """Chuyển facts sang dạng mô tả để tránh lộ predicate name.

    Args:
        row: Row scenario gốc.

    Returns:
        dict[str, Any]: Facts/missing facts đã diễn giải.
    """
    specs = row["rules"]["predicate_specs"]
    facts = row["facts"]["values"]
    missing = row["facts"]["missing"]
    described_facts = {
        specs.get(predicate, {}).get("description", predicate): value
        for predicate, value in facts.items()
    }
    described_missing = [
        specs.get(predicate, {}).get("description", predicate) for predicate in missing
    ]
    return {
        "facts": described_facts,
        "missing_facts": described_missing,
    }


def build_answer_messages(row: dict[str, Any]) -> list[dict[str, str]]:
    """Tạo messages cho QA with verification.

    Args:
        row: Row scenario gốc đã có facts và verification narrative.

    Returns:
        list[dict[str, str]]: Messages system + user.
    """
    task_config = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
    messages = MessageBuilder.create_messages_qa_with_verification(
        task_config=task_config,
        input=row["question"],
        legal_context=_format_legal_context(row.get("relevant_laws", [])),
        verified_facts=_human_facts(row=row),
        rule_verification=row["verification"]["narrative"],
    )
    messages[0]["content"] = (
        messages[0]["content"]
        + "\n\nQUY TẮC BẮT BUỘC: Không viết mã rule, không viết tên predicate, "
        "không viết cụm rule_verification. Hãy diễn giải tự nhiên từ tình tiết, "
        "kết quả kiểm chứng và căn cứ pháp luật."
    )
    return messages
