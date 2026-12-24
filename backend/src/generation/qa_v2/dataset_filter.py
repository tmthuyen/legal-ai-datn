"""Lọc bỏ các row có lỗi câu hỏi cứng khỏi dataset QA V2.

Module cung cấp thao tác lọc row theo ``status_reasons`` của câu hỏi, tạo bản
sao lưu trước khi sửa và đồng bộ lại ``failed_items.jsonl``, ``manifest.json``,
``checkpoint.json`` cùng báo cáo kết quả.
"""

from collections import Counter
from pathlib import Path

from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(name="qa_v2_dataset_filter", filename="qa_v2_dataset_filter.log")

HARD_QUESTION_REASON_CODES: frozenset[str] = frozenset(
    {
        "QUESTION_TOO_SHORT",
        "QUESTION_HAS_PROVISION_REF",
        "QUESTION_HAS_DOCUMENT_NAME",
        "QUESTION_HAS_MARKER",
        "QUESTION_COPIED_CONTENT",
        "QUESTION_PLACEHOLDER_NAME",
        "QUESTION_READ_BACK_LAW",
        "DUPLICATE_QUESTION",
    }
)

_BACKUP_SUFFIX = ".before_drop_question_errors"


def drop_hard_question_error_rows(
    dataset_dir: Path,
    apply: bool = False,
) -> dict[str, object]:
    """Lọc các row có lỗi câu hỏi cứng khỏi dataset QA V2.

    Args:
        dataset_dir: Thư mục dataset QA V2 cần lọc.
        apply: Nếu ``True`` thì ghi thay đổi ra file; nếu ``False`` chỉ thống kê.

    Returns:
        dict[str, object]: Báo cáo số row giữ lại, số row bị loại và lý do.

    Raises:
        FileNotFoundError: Khi không tìm thấy ``scenario_qa.jsonl``.
    """
    scenario_path = dataset_dir / "scenario_qa.jsonl"
    if not scenario_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {scenario_path}")

    rows = FileUtil.load_jsonl_file(file_path=scenario_path)
    kept_rows: list[dict] = []
    dropped_rows: list[dict] = []
    reason_counts: Counter[str] = Counter()

    for row in rows:
        codes = _extract_reason_codes(row=row)
        matched_codes = sorted(codes & HARD_QUESTION_REASON_CODES)
        if matched_codes:
            dropped_rows.append(row)
            reason_counts.update(matched_codes)
        else:
            kept_rows.append(row)

    report: dict[str, object] = {
        "dataset_dir": str(dataset_dir),
        "applied": apply,
        "total_before": len(rows),
        "total_after": len(kept_rows),
        "dropped_count": len(dropped_rows),
        "kept_count": len(kept_rows),
        "by_reason": dict(reason_counts),
        "dropped_items": [
            {
                "id": row.get("id"),
                "article_id": row.get("article_id"),
                "status": row.get("status"),
                "reasons": sorted(
                    _extract_reason_codes(row=row) & HARD_QUESTION_REASON_CODES
                ),
            }
            for row in dropped_rows
        ],
    }
    if not apply:
        return report

    backup_paths = _create_backups(dataset_dir=dataset_dir)
    report["backup_files"] = backup_paths

    FileUtil.save_jsonl_file(
        data=kept_rows,
        dir=dataset_dir,
        file_name="scenario_qa.jsonl",
    )
    failed_report = _filter_failed_items(
        dataset_dir=dataset_dir,
        dropped_rows=dropped_rows,
    )
    report["failed_items"] = failed_report

    manifest_report = _update_manifest(
        dataset_dir=dataset_dir,
        rows=kept_rows,
    )
    report["manifest"] = manifest_report

    checkpoint_report = _update_checkpoint(
        dataset_dir=dataset_dir,
        rows=kept_rows,
        dropped_rows=dropped_rows,
    )
    report["checkpoint"] = checkpoint_report

    FileUtil.save_json_object(
        data=report,
        dir=dataset_dir,
        file_name="drop_question_errors_report.json",
    )
    LOGGER.info(
        "Đã loại %s row lỗi câu hỏi cứng, còn lại %s row.",
        len(dropped_rows),
        len(kept_rows),
    )
    return report


def _extract_reason_codes(row: dict) -> set[str]:
    """Lấy tập mã lý do từ ``status_reasons`` của một row.

    Args:
        row: Row QA dạng dict.

    Returns:
        set[str]: Tập mã lý do.
    """
    reasons = row.get("status_reasons")
    if not isinstance(reasons, list):
        return set()
    codes: set[str] = set()
    for reason in reasons:
        if isinstance(reason, dict):
            code = reason.get("code") or reason.get("reason_code")
            if code:
                codes.add(str(code))
    return codes


def _create_backups(dataset_dir: Path) -> dict[str, str]:
    """Tạo bản sao lưu các file dataset trước khi ghi thay đổi.

    Args:
        dataset_dir: Thư mục dataset.

    Returns:
        dict[str, str]: Mapping tên file gốc -> đường dẫn backup.
    """
    backup_paths: dict[str, str] = {}
    jsonl_files = ("scenario_qa.jsonl", "failed_items.jsonl")
    for file_name in jsonl_files:
        source_path = dataset_dir / file_name
        if not source_path.exists():
            continue
        backup_path = dataset_dir / f"{file_name}{_BACKUP_SUFFIX}"
        if not backup_path.exists():
            rows = FileUtil.load_jsonl_file(file_path=source_path)
            FileUtil.save_jsonl_file(
                data=rows,
                dir=dataset_dir,
                file_name=backup_path.name,
            )
        backup_paths[file_name] = str(backup_path)

    json_files = ("manifest.json", "checkpoint.json")
    for file_name in json_files:
        source_path = dataset_dir / file_name
        if not source_path.exists():
            continue
        backup_path = dataset_dir / f"{file_name}{_BACKUP_SUFFIX}"
        if not backup_path.exists():
            data = FileUtil.load_json_file(file_path=source_path)
            if isinstance(data, dict):
                FileUtil.save_json_object(
                    data=data,
                    dir=dataset_dir,
                    file_name=backup_path.name,
                )
        backup_paths[file_name] = str(backup_path)
    return backup_paths


def _filter_failed_items(
    dataset_dir: Path,
    dropped_rows: list[dict],
) -> dict[str, object]:
    """Lọc các failed item trùng câu hỏi với row bị loại.

    Args:
        dataset_dir: Thư mục dataset.
        dropped_rows: Danh sách row bị loại.

    Returns:
        dict[str, object]: Thống kê trước/sau khi lọc.
    """
    failed_path = dataset_dir / "failed_items.jsonl"
    if not failed_path.exists():
        return {"exists": False, "before": 0, "after": 0, "removed": 0}

    failed_items = FileUtil.load_jsonl_file(file_path=failed_path)
    dropped_keys = {
        (
            str(row.get("article_id", "")),
            str(row.get("question", "")).strip(),
        )
        for row in dropped_rows
    }
    kept_items: list[dict] = []
    removed = 0
    for item in failed_items:
        raw_item = item.get("raw_item")
        question = ""
        if isinstance(raw_item, dict):
            question = str(raw_item.get("question", "")).strip()
        key = (str(item.get("article_id", "")), question)
        if key in dropped_keys:
            removed += 1
            continue
        kept_items.append(item)

    FileUtil.save_jsonl_file(
        data=kept_items,
        dir=dataset_dir,
        file_name="failed_items.jsonl",
    )
    return {
        "exists": True,
        "before": len(failed_items),
        "after": len(kept_items),
        "removed": removed,
    }


def _update_manifest(
    dataset_dir: Path,
    rows: list[dict],
) -> dict[str, object]:
    """Cập nhật lại ``counts`` trong ``manifest.json`` theo các row còn lại.

    Args:
        dataset_dir: Thư mục dataset.
        rows: Danh sách row còn lại.

    Returns:
        dict[str, object]: Thống kê mới và cờ cập nhật.
    """
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.exists():
        return {"updated": False, "reason": "manifest_not_found"}

    manifest = FileUtil.load_json_file(file_path=manifest_path)
    if not isinstance(manifest, dict):
        return {"updated": False, "reason": "manifest_invalid"}

    counts = _build_counts(rows=rows)
    manifest["counts"] = counts
    FileUtil.save_json_object(
        data=manifest,
        dir=dataset_dir,
        file_name="manifest.json",
    )
    return {"updated": True, "counts": counts}


def _build_counts(rows: list[dict]) -> dict[str, object]:
    """Tính thống kê counts cho manifest từ danh sách row.

    Args:
        rows: Danh sách row QA.

    Returns:
        dict[str, object]: Thống kê tổng, trạng thái, variant và reasoning.
    """
    status_counts = Counter(str(row.get("status", "")) for row in rows)
    variant_counts = Counter(str(row.get("variant_type", "")) for row in rows)
    reasoning_counts = Counter(str(row.get("reasoning_type", "")) for row in rows)
    articles = {str(row.get("article_id", "")) for row in rows if row.get("article_id")}
    return {
        "total": len(rows),
        "articles": len(articles),
        "by_status": dict(status_counts),
        "by_variant_type": dict(variant_counts),
        "by_reasoning_type": dict(reasoning_counts),
    }


def _update_checkpoint(
    dataset_dir: Path,
    rows: list[dict],
    dropped_rows: list[dict],
) -> dict[str, object]:
    """Cập nhật checkpoint của các Article bị ảnh hưởng bởi việc lọc row.

    Args:
        dataset_dir: Thư mục dataset.
        rows: Danh sách row còn lại.
        dropped_rows: Danh sách row bị loại.

    Returns:
        dict[str, object]: Danh sách Article đã cập nhật và cờ cập nhật.
    """
    checkpoint_path = dataset_dir / "checkpoint.json"
    if not checkpoint_path.exists():
        return {"updated": False, "reason": "checkpoint_not_found"}

    checkpoint = FileUtil.load_json_file(file_path=checkpoint_path)
    if not isinstance(checkpoint, dict):
        return {"updated": False, "reason": "checkpoint_invalid"}

    articles = checkpoint.get("articles")
    if not isinstance(articles, dict):
        return {"updated": False, "reason": "checkpoint_articles_invalid"}

    affected_article_ids = {
        str(row.get("article_id", "")) for row in dropped_rows if row.get("article_id")
    }
    rows_by_article: dict[str, list[dict]] = {}
    for row in rows:
        article_id = str(row.get("article_id", ""))
        rows_by_article.setdefault(article_id, []).append(row)

    updated_articles: list[str] = []
    for article_id in sorted(affected_article_ids):
        article_entry = articles.get(article_id)
        if not isinstance(article_entry, dict):
            continue
        article_rows = rows_by_article.get(article_id, [])
        _refresh_article_checkpoint(
            article_entry=article_entry,
            article_rows=article_rows,
        )
        updated_articles.append(article_id)

    FileUtil.save_json_object(
        data=checkpoint,
        dir=dataset_dir,
        file_name="checkpoint.json",
    )
    return {"updated": True, "articles": updated_articles}


def _refresh_article_checkpoint(
    article_entry: dict,
    article_rows: list[dict],
) -> None:
    """Tính lại các trường thống kê của một Article trong checkpoint.

    Args:
        article_entry: Dict checkpoint của Article.
        article_rows: Danh sách row còn lại của Article.
    """
    status_counts: Counter[str] = Counter()
    group_statuses: dict[str, set[str]] = {}
    for row in article_rows:
        status = str(row.get("status", "ok"))
        status_counts[status] += 1
        group_id = str(row.get("scenario_group_id", ""))
        if group_id:
            group_statuses.setdefault(group_id, set()).add(status)

    group_status: dict[str, str] = {}
    for group_id, statuses in group_statuses.items():
        if "failed" in statuses:
            group_status[group_id] = "failed"
        elif "warning" in statuses:
            group_status[group_id] = "warning"
        else:
            group_status[group_id] = "ok"

    if not article_rows:
        article_status = "failed"
    elif status_counts.get("failed", 0) > 0 or status_counts.get("warning", 0) > 0:
        article_status = "warning"
    else:
        article_status = "ok"

    article_entry["status"] = article_status
    article_entry["generated_items"] = len(article_rows)
    article_entry["status_counts"] = {
        "ok": status_counts.get("ok", 0),
        "warning": status_counts.get("warning", 0),
        "failed": status_counts.get("failed", 0),
    }
    article_entry["group_status"] = group_status
