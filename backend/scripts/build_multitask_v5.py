"""Build dataset multitask v5 từ v4 và 2 nguồn QA scenario mới."""

import hashlib
import json
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.rag.rag_service import format_legal_context
from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.utils.file_util import FileUtil

V4_DIR = Path("data/datasets/multitask/v4")
V5_DIR = Path("data/datasets/multitask/v5")
QA_SOURCES = [
    (
        "regen",
        "regen:",
        Path(
            "data/datasets/qa/v2/generated_gemini_v1_regen/scenario_qa.jsonl"
        ),
    ),
    (
        "ref_exc",
        "ref_exc:",
        Path(
            "data/datasets/qa/v2/generated_ref_exception_articles/scenario_qa.jsonl"
        ),
    ),
]
ARCHIVE_KEYS = [
    "task_id",
    "row_id",
    "source_id",
    "variant_index",
    "row_type",
    "article_id",
    "split",
    "qa_type",
    "category",
    "source",
    "question",
    "answers",
    "relevant_documents",
    "relevant_laws",
    "rules",
    "facts",
    "verification",
    "generation_meta",
    "input",
    "legal_context",
    "output",
    "output_format",
    "messages",
]
TRAIN_KEYS = [
    "task_id",
    "row_id",
    "source_id",
    "variant_index",
    "row_type",
    "article_id",
    "split",
    "qa_type",
    "category",
    "source",
    "question",
    "answers",
    "relevant_documents",
    "relevant_laws",
    "generation_meta",
    "input",
    "legal_context",
    "output",
    "output_format",
    "messages",
]
EXCEPTION_VARIANTS = {
    "NGOAI_LE_TRONG_DIEU",
    "NGOAI_LE_DIEU_KHAC",
}


def _load_jsonl(path: Path) -> list[dict[str, object]]:
    """Đọc JSONL.

    Args:
        path: Đường dẫn file.

    Returns:
        list[dict[str, object]]: Danh sách object.
    """
    return FileUtil.load_jsonl_file(file_path=path)


def _article_split(article_id: str) -> str:
    """Gán split deterministic theo article_id.

    Args:
        article_id: Mã Article.

    Returns:
        str: train/val/test.
    """
    digest = hashlib.md5(article_id.encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) % 100
    if bucket < 80:
        return "train"
    if bucket < 90:
        return "val"
    return "test"


def _exception_split(index: int) -> str:
    """Gán split ngẫu nhiên có seed cho row ngoại lệ.

    Args:
        index: Thứ tự row ngoại lệ.

    Returns:
        str: train/val/test.
    """
    bucket = (index * 37 + 13) % 100
    if bucket < 80:
        return "train"
    if bucket < 90:
        return "val"
    return "test"


def _build_messages(
    question: str,
    legal_context: str,
    answer: str,
) -> list[dict[str, str]]:
    """Dựng messages system/user/assistant cho QA.

    Args:
        question: Câu hỏi.
        legal_context: Context pháp lý đã format.
        answer: Câu trả lời.

    Returns:
        list[dict[str, str]]: Danh sách messages.
    """
    task_config = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]
    messages = MessageBuilder.create_messages_qa(
        task_config=task_config,
        input=question,
        legal_context=legal_context,
    )
    messages.append({"role": "assistant", "content": answer})
    return messages


def _validate_rows(rows: list[dict[str, object]]) -> list[str]:
    """Validate nhanh schema và message của v5.

    Args:
        rows: Danh sách row archive.

    Returns:
        list[str]: Danh sách lỗi.
    """
    errors: list[str] = []
    seen_ids: set[str] = set()
    for row in rows:
        row_id = str(row.get("row_id", ""))
        if row_id in seen_ids:
            errors.append(f"DUPLICATE_ROW_ID: {row_id}")
        seen_ids.add(row_id)
        if list(row.keys()) != ARCHIVE_KEYS:
            errors.append(f"KEY_MISMATCH: {row_id}")
        if row.get("task_id") == TaskId.LEGAL_QUESTION_ANSWERING.value:
            messages = row.get("messages")
            if not isinstance(messages, list) or len(messages) != 3:
                errors.append(f"BAD_MESSAGES: {row_id}")
            else:
                roles = [message.get("role") for message in messages]
                if roles != ["system", "user", "assistant"]:
                    errors.append(f"BAD_ROLES: {row_id}")
                if messages[2].get("content") != row.get("output"):
                    errors.append(f"ASSISTANT_OUTPUT_MISMATCH: {row_id}")
            if row.get("input") != row.get("question"):
                errors.append(f"INPUT_QUESTION_MISMATCH: {row_id}")
            answers = row.get("answers")
            if not isinstance(answers, dict) or answers.get("original") != row.get(
                "output"
            ):
                errors.append(f"ANSWER_OUTPUT_MISMATCH: {row_id}")
    return errors


def _to_train_row(row: dict[str, object]) -> dict[str, object]:
    """Lọc row archive về đúng 20 key train.

    Args:
        row: Row archive.

    Returns:
        dict[str, object]: Row train.
    """
    return {key: row.get(key) for key in TRAIN_KEYS}


def main() -> int:
    """Build multitask v5.

    Returns:
        int: Exit code.
    """
    v4_path = V4_DIR / "all_rows.jsonl"
    if not v4_path.exists():
        raise CustomException(
            message=f"Không tìm thấy v4 all_rows: {v4_path}",
            status_code=404,
            error_code="V4_NOT_FOUND",
        )
    v4_rows = _load_jsonl(v4_path)
    kept_v4: list[dict[str, object]] = []
    removed_old_scenario = 0
    article_split_map: dict[str, str] = {}
    for row in v4_rows:
        is_qa = row.get("task_id") == TaskId.LEGAL_QUESTION_ANSWERING.value
        if is_qa and row.get("qa_type") == "scenario":
            removed_old_scenario += 1
            continue
        kept_v4.append(row)
        article_id = str(row.get("article_id", ""))
        split = str(row.get("split", ""))
        if article_id and split and article_id not in article_split_map:
            article_split_map[article_id] = split

    new_rows: list[dict[str, object]] = []
    exception_index = 0
    source_stats: dict[str, dict[str, int]] = {}
    variant_index_counter: dict[tuple[str, str, str], int] = defaultdict(int)
    for source_name, prefix, source_path in QA_SOURCES:
        if not source_path.exists():
            raise CustomException(
                message=f"Không tìm thấy nguồn QA: {source_path}",
                status_code=404,
                error_code="SOURCE_QA_NOT_FOUND",
            )
        rows = _load_jsonl(source_path)
        kept = [row for row in rows if row.get("status") != "failed"]
        source_stats[source_name] = {
            "total": len(rows),
            "failed_dropped": len(rows) - len(kept),
            "kept": len(kept),
        }
        for row in kept:
            original_id = str(row.get("id", ""))
            row_id = f"{prefix}{original_id}"
            article_id = str(row.get("article_id", ""))
            variant_type = str(row.get("variant_type", ""))
            scenario_group = str(row.get("scenario_group_id", ""))
            group_key = (prefix, article_id, scenario_group)
            variant_index = variant_index_counter[group_key]
            variant_index_counter[group_key] += 1
            if variant_type in EXCEPTION_VARIANTS:
                split = _exception_split(exception_index)
                exception_index += 1
            else:
                split = article_split_map.get(article_id) or _article_split(
                    article_id
                )
                article_split_map.setdefault(article_id, split)
            answer = str(row.get("answer", ""))
            question = str(row.get("question", ""))
            relevant_laws = row.get("relevant_laws") or []
            if isinstance(relevant_laws, list):
                relevant_laws = sorted(
                    relevant_laws,
                    key=lambda law: int(law.get("citation_id", 0))
                    if isinstance(law, dict)
                    else 0,
                )
            legal_context = format_legal_context(relevant_laws)
            messages = _build_messages(
                question=question,
                legal_context=legal_context,
                answer=answer,
            )
            generation_meta = {
                "variant_type": variant_type,
                "reasoning_type": row.get("reasoning_type"),
                "scenario_group_id": scenario_group,
                "status": row.get("status"),
                "attempt": row.get("attempt"),
                "original_id": original_id,
                "unresolved_facts": row.get("unresolved_facts", []),
                "source_dataset": source_name,
            }
            bank: dict[str, object] = {
                "task_id": TaskId.LEGAL_QUESTION_ANSWERING.value,
                "row_id": row_id,
                "source_id": row_id,
                "variant_index": variant_index,
                "row_type": variant_type,
                "article_id": article_id,
                "split": split,
                "qa_type": "scenario",
                "category": row.get("category"),
                "source": "synthetic_v2",
                "question": question,
                "answers": {
                    "original": answer,
                    "with_verification": None,
                },
                "relevant_documents": row.get("relevant_documents") or [],
                "relevant_laws": relevant_laws,
                "rules": None,
                "facts": None,
                "verification": None,
                "generation_meta": generation_meta,
                "input": question,
                "legal_context": legal_context,
                "output": answer,
                "output_format": "text",
                "messages": messages,
            }
            new_rows.append({key: bank.get(key) for key in ARCHIVE_KEYS})

    all_rows = kept_v4 + new_rows
    validation_errors = _validate_rows(all_rows)
    if validation_errors:
        print(
            json.dumps(
                {
                    "status": "validation_failed",
                    "error_count": len(validation_errors),
                    "errors": validation_errors[:20],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    FileUtil.save_jsonl_file(
        data=all_rows,
        dir=V5_DIR,
        file_name="all_rows.jsonl",
    )
    legal_qa_rows = [
        _to_train_row(row)
        for row in all_rows
        if row.get("task_id") == TaskId.LEGAL_QUESTION_ANSWERING.value
    ]
    fact_rows = [
        _to_train_row(row)
        for row in all_rows
        if row.get("task_id") == TaskId.LEGAL_FACT_EXTRACTION.value
    ]
    verification_rows = [
        _to_train_row(row)
        for row in all_rows
        if row.get("task_id")
        == TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION.value
    ]
    FileUtil.save_jsonl_file(
        data=legal_qa_rows,
        dir=V5_DIR,
        file_name="legal_qa.jsonl",
    )
    FileUtil.save_jsonl_file(
        data=fact_rows,
        dir=V5_DIR,
        file_name="fact_extraction.jsonl",
    )
    FileUtil.save_jsonl_file(
        data=verification_rows,
        dir=V5_DIR,
        file_name="legal_qa_with_verification.jsonl",
    )
    task_counts = Counter(str(row.get("task_id")) for row in all_rows)
    schema = {
        "contract": "docs/contracts/CONTRACT_MULTITASK.md",
        "archive_keys": ARCHIVE_KEYS,
        "train_keys": TRAIN_KEYS,
        "answers_keys": ["original", "with_verification"],
        "rules_keys": ["rule_ids", "rule_bundle", "predicate_specs"],
        "facts_keys": ["facts", "missing_facts", "evidence"],
        "fact_extraction_output_keys": ["facts"],
        "fact_extraction_output_item_keys": ["predicate", "value", "evidence"],
        "verification_keys": ["results", "working_facts", "rendered", "narrative"],
        "task_ids": [
            TaskId.LEGAL_FACT_EXTRACTION.value,
            TaskId.LEGAL_QUESTION_ANSWERING.value,
            TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION.value,
        ],
        "row_counts": dict(task_counts),
        "archive_row_count": len(all_rows),
        "n_variants": 10,
    }
    FileUtil.save_json_object(
        data=schema,
        dir=V5_DIR,
        file_name="schema.json",
    )
    new_qa_rows = [row for row in new_rows]
    report = {
        "source_stats": source_stats,
        "v4": {
            "total": len(v4_rows),
            "removed_old_scenario": removed_old_scenario,
            "kept": len(kept_v4),
        },
        "new_scenario_rows": len(new_qa_rows),
        "new_by_source": dict(
            Counter(row["generation_meta"]["source_dataset"] for row in new_qa_rows)
        ),
        "new_by_split": dict(Counter(row["split"] for row in new_qa_rows)),
        "new_exception_by_split": dict(
            Counter(
                row["split"]
                for row in new_qa_rows
                if row["row_type"] in EXCEPTION_VARIANTS
            )
        ),
        "new_by_variant": dict(Counter(row["row_type"] for row in new_qa_rows)),
        "new_articles": len({row["article_id"] for row in new_qa_rows}),
        "legal_qa_rows": len(legal_qa_rows),
        "qa_by_type": dict(
            Counter(str(row.get("qa_type")) for row in legal_qa_rows)
        ),
        "qa_by_source": dict(
            Counter(str(row.get("source")) for row in legal_qa_rows)
        ),
        "task_counts": dict(task_counts),
        "validation_errors": 0,
    }
    FileUtil.save_json_object(
        data=report,
        dir=V5_DIR,
        file_name="eda_report.json",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
