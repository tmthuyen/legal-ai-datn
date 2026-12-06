"""
Gộp batch Legal QA, phân loại BLDS 2015/HNGĐ 2014 và enrich file target bằng graph.

Chạy (từ thư mục `backend/`):
    python scripts/build_crawled_legal_qa_and_map_graph.py [batch_dir] [output_dir]

    python scripts/build_crawled_legal_qa_and_map_graph.py data/processed_legal_qa/batch data/processed_legal_qa/mapped
"""

from __future__ import annotations

import argparse
import importlib
import sys
import unicodedata
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from src.common.setting_config import get_settings
from src.graph.graph_repository import LegalGraphRepository
from src.graph.neo4j_client import Neo4jClient
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

anonymous_module = importlib.import_module("build_anonymous_legal_qa_and_map_graph")
CitationRef = anonymous_module.CitationRef
GraphCitationResolver = anonymous_module.GraphCitationResolver

logger = setup_logger(
    name="build_crawled_legal_qa_and_map_graph",
    filename="build_crawled_legal_qa_and_map_graph.log",
)

DEFAULT_BATCH_DIR = BACKEND_DIR / "data/processed_legal_qa/batch"
DEFAULT_OUTPUT_DIR = BACKEND_DIR / "data/processed_legal_qa/mapped"
MERGED_FILE_NAME = "merged_legal_qa.jsonl"
FILE1_NAME = "final_legal_qa_civil_family.jsonl"
FILE2_NAME = "legal_qa_mixed_documents.jsonl"
FILE3_NAME = "legal_qa_other_documents.jsonl"
STATS_FILE_NAME = "legal_qa_civil_family_stats.json"

WRONG_EDITION_MARKERS = {
    "BLDS": ("1995", "2005", "2025"),
    "HNGD": ("2000", "1995", "2010"),
}
CANONICAL_DOCUMENT_NAMES = {
    "BLDS_2015": "Bộ luật Dân sự 2015",
    "LUAT_HNGD_2014": "Luật Hôn nhân và gia đình 2014",
}
FILE1_FIELDS = [
    "id",
    "url",
    "source",
    "title",
    "category",
    "question",
    "answer",
    "collected_at_utc",
    "relevant_documents",
    "relevant_laws",
]


def normalize_text(text: str) -> str:
    """Chuẩn hóa text để so khớp tên văn bản.

    Args:
        text: Chuỗi đầu vào.

    Returns:
        Chuỗi đã chuẩn hóa Unicode NFC, lowercase, bỏ khoảng trắng thừa.
    """
    value = unicodedata.normalize("NFC", text or "")
    value = value.lower().replace("\u00a0", " ")
    return " ".join(value.split())


def detect_law_family(document_name: str) -> str | None:
    """Xác định họ văn bản từ tên văn bản.

    Args:
        document_name: Tên văn bản trong relevant_laws.

    Returns:
        Mã họ văn bản (`BLDS`, `HNGD`) hoặc None.
    """
    normalized = normalize_text(text=document_name)
    if "hôn nhân" in normalized and "gia đình" in normalized:
        return "HNGD"
    if "bộ luật dân sự" in normalized:
        return "BLDS"
    return None


def detect_target_document_id(document_name: str) -> str | None:
    """Xác định document_id target chính xác từ tên văn bản.

    Args:
        document_name: Tên văn bản trong relevant_laws.

    Returns:
        `BLDS_2015` hoặc `LUAT_HNGD_2014` khi là phiên bản target; None nếu không.
    """
    family = detect_law_family(document_name=document_name)
    if family is None:
        return None
    normalized = normalize_text(text=document_name)
    for marker in WRONG_EDITION_MARKERS[family]:
        if marker in normalized:
            return None
    if family == "BLDS":
        return "BLDS_2015"
    return "LUAT_HNGD_2014"


def classify_row(row: dict[str, object]) -> str:
    """Phân loại row theo luật trong relevant_laws.

    Args:
        row: Row dữ liệu đã gộp.

    Returns:
        Nhãn file: `file1`, `file2`, hoặc `file3`.
    """
    laws_value = row.get("relevant_laws")
    laws = laws_value if isinstance(laws_value, list) else []
    if not laws:
        return "file3"

    has_family = False
    all_exact_target = True
    for law in laws:
        law_dict = law if isinstance(law, dict) else {}
        document_name = str(law_dict.get("document_name") or "")
        family = detect_law_family(document_name=document_name)
        target_id = detect_target_document_id(document_name=document_name)
        if family is not None:
            has_family = True
        if target_id is None:
            all_exact_target = False

    if all_exact_target and laws:
        return "file1"
    if has_family:
        return "file2"
    return "file3"


def read_batch_rows(batch_dir: Path) -> list[dict[str, object]]:
    """Đọc và gộp tất cả row từ các file JSONL trong batch.

    Args:
        batch_dir: Thư mục chứa file batch JSONL.

    Returns:
        Danh sách row đã gộp theo thứ tự tên file.

    Raises:
        FileNotFoundError: Khi thư mục batch không tồn tại.
        ValueError: Khi không tìm thấy file JSONL trong batch.
    """
    if not batch_dir.exists():
        raise FileNotFoundError(f"Batch dir not found: {batch_dir}")

    batch_files = sorted(batch_dir.glob("*.jsonl"))
    if not batch_files:
        raise ValueError(f"No JSONL files found in {batch_dir}")

    rows: list[dict[str, object]] = []
    for file_path in batch_files:
        loaded_rows = FileUtil.load_jsonl_file(file_path=file_path)
        for row in loaded_rows:
            if isinstance(row, dict):
                rows.append(dict(row))
    return rows


def dedupe_rows(
    rows: list[dict[str, object]],
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Loại row trùng theo id hoặc content_sha256.

    Args:
        rows: Danh sách row đã gộp.

    Returns:
        Tuple gồm danh sách row đã dedupe và thống kê dedupe.
    """
    deduped: list[dict[str, object]] = []
    seen_keys: set[str] = set()
    duplicate_rows = 0

    for row in rows:
        row_id = row.get("id")
        content_sha = row.get("content_sha256")
        if isinstance(row_id, str) and row_id.strip():
            key = f"id:{row_id.strip()}"
        elif isinstance(content_sha, str) and content_sha.strip():
            key = f"sha:{content_sha.strip()}"
        else:
            key = f"obj:{id(row)}"

        if key in seen_keys:
            duplicate_rows += 1
            continue
        seen_keys.add(key)
        deduped.append(row)

    stats = {
        "total_rows_before_dedupe": len(rows),
        "total_merged_rows": len(deduped),
        "duplicate_rows_removed": duplicate_rows,
        "distinct_ids": len(
            {
                str(row.get("id")).strip()
                for row in deduped
                if isinstance(row.get("id"), str) and str(row.get("id")).strip()
            }
        ),
    }
    return deduped, stats


def build_citation_ref(document_id: str, hierarchy: dict[str, object]) -> CitationRef:
    """Tạo CitationRef từ hierarchy của row batch.

    Args:
        document_id: Mã văn bản target.
        hierarchy: Hierarchy từ relevant_laws.

    Returns:
        CitationRef dùng cho resolve graph.
    """
    article_value = hierarchy.get("article")
    clause_value = hierarchy.get("clause")
    point_value = hierarchy.get("point")
    article = "" if article_value is None else str(article_value).strip()
    clause = (
        None
        if clause_value is None or str(clause_value).strip() == ""
        else str(clause_value).strip()
    )
    point_raw = (
        None
        if point_value is None or str(point_value).strip() == ""
        else str(point_value).strip()
    )
    point = point_raw.lower() if point_raw else None
    return CitationRef(
        document_id=document_id, article=article, clause=clause, point=point
    )


def enrich_relevant_law(
    law: dict[str, object],
    resolver: GraphCitationResolver,
    resolution_stats: dict[str, object],
) -> dict[str, object]:
    """Bổ sung document_id/node_id/hierarchy cho một relevant_law.

    Args:
        law: Entry relevant_law gốc.
        resolver: Resolver graph.
        resolution_stats: Bộ đếm thống kê resolve.

    Returns:
        Entry relevant_law đã enrich.
    """
    document_name = str(law.get("document_name") or "")
    document_id = detect_target_document_id(document_name=document_name)
    hierarchy_value = law.get("hierarchy")
    hierarchy = dict(hierarchy_value) if isinstance(hierarchy_value, dict) else {}
    ref = build_citation_ref(document_id=str(document_id or ""), hierarchy=hierarchy)

    resolved = resolver.resolve(ref=ref)
    resolved_hierarchy_value = resolved.get("hierarchy")
    resolved_hierarchy = (
        dict(resolved_hierarchy_value)
        if isinstance(resolved_hierarchy_value, dict)
        else {}
    )

    merged_hierarchy: dict[str, object] = {
        "article": hierarchy.get("article"),
        "clause": hierarchy.get("clause"),
        "point": hierarchy.get("point"),
        "section": hierarchy.get("section"),
        "subsection": hierarchy.get("subsection"),
        "part": hierarchy.get("part"),
        "chapter": hierarchy.get("chapter"),
    }
    for key in ["section", "subsection", "part", "chapter"]:
        if merged_hierarchy.get(key) in (None, "") and resolved_hierarchy.get(
            key
        ) not in (None, ""):
            merged_hierarchy[key] = resolved_hierarchy.get(key)
    for key in ["article", "clause", "point"]:
        if merged_hierarchy.get(key) in (None, "") and resolved_hierarchy.get(
            key
        ) not in (None, ""):
            merged_hierarchy[key] = resolved_hierarchy.get(key)

    node_id = resolved.get("node_id")
    resolution_stats["occurrences"] = int(resolution_stats["occurrences"]) + 1
    if isinstance(node_id, str) and node_id:
        resolution_stats["resolved_occurrences"] = (
            int(resolution_stats["resolved_occurrences"]) + 1
        )
    else:
        resolution_stats["unresolved_occurrences"] = (
            int(resolution_stats["unresolved_occurrences"]) + 1
        )
        unresolved_list = resolution_stats["unresolved_refs"]
        if isinstance(unresolved_list, list):
            unresolved_list.append(
                {
                    "document_id": document_id,
                    "citation": str(law.get("citation") or ""),
                    "article": hierarchy.get("article"),
                    "clause": hierarchy.get("clause"),
                    "point": hierarchy.get("point"),
                }
            )

    enriched: dict[str, object] = dict(law)
    enriched["document_name"] = document_name
    enriched["document_id"] = document_id
    enriched["node_id"] = node_id if isinstance(node_id, str) else None
    enriched["hierarchy"] = merged_hierarchy
    return enriched


def build_relevant_documents(laws: list[dict[str, object]]) -> list[dict[str, str]]:
    """Tạo danh sách relevant_documents từ relevant_laws đã enrich.

    Args:
        laws: Danh sách relevant_laws đã enrich.

    Returns:
        Danh sách document_id/document_name đã dedupe.
    """
    documents: list[dict[str, str]] = []
    seen: set[str] = set()
    for law in laws:
        document_id = str(law.get("document_id") or "")
        if not document_id or document_id in seen:
            continue
        seen.add(document_id)
        documents.append(
            {
                "document_id": document_id,
                "document_name": CANONICAL_DOCUMENT_NAMES.get(
                    document_id, str(law.get("document_name") or document_id)
                ),
            }
        )
    return documents


def build_file1_row(
    row: dict[str, object],
    resolver: GraphCitationResolver,
    resolution_stats: dict[str, object],
) -> tuple[dict[str, object] | None, bool]:
    """Tạo row file1 đã enrich hoặc đánh dấu chuyển file2.

    Args:
        row: Row gốc thuộc nhóm file1.
        resolver: Resolver graph.
        resolution_stats: Bộ đếm thống kê resolve.

    Returns:
        Tuple (row_output, moved_to_file2). row_output là None khi row bị chuyển.
    """
    laws_value = row.get("relevant_laws")
    laws = laws_value if isinstance(laws_value, list) else []
    enriched_laws: list[dict[str, object]] = []
    has_null_node = False

    for index, law in enumerate(laws, start=1):
        law_dict = dict(law) if isinstance(law, dict) else {}
        enriched = enrich_relevant_law(
            law=law_dict, resolver=resolver, resolution_stats=resolution_stats
        )
        enriched["citation_id"] = index
        if not isinstance(enriched.get("node_id"), str) or not enriched.get("node_id"):
            has_null_node = True
        enriched_laws.append(enriched)

    if has_null_node:
        return None, True

    output: dict[str, object] = {}
    for key in FILE1_FIELDS:
        if key == "relevant_documents":
            output[key] = build_relevant_documents(laws=enriched_laws)
        elif key == "relevant_laws":
            output[key] = enriched_laws
        else:
            output[key] = row.get(key)
    return output, False


def collect_file1_stats(
    rows: list[dict[str, object]], source_file: Path
) -> dict[str, object]:
    """Tính thống kê cho file1 theo category, source, document và content.

    Args:
        rows: Danh sách row file1.
        source_file: Đường dẫn file file1.

    Returns:
        Dict thống kê file1.
    """
    category_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    document_stats: dict[str, dict[str, object]] = {}
    total_entries = 0
    content_null_entries = 0
    rows_with_any_null_content = 0
    laws_per_row: dict[str, int] = {}
    documents_per_row: dict[str, int] = {}

    for row in rows:
        category = str(row.get("category") or "")
        source = str(row.get("source") or "")
        category_counts[category] = category_counts.get(category, 0) + 1
        source_counts[source] = source_counts.get(source, 0) + 1

        laws_value = row.get("relevant_laws")
        laws = laws_value if isinstance(laws_value, list) else []
        row_document_ids: set[str] = set()
        row_document_names: set[str] = set()
        row_has_null_content = False

        for law in laws:
            law_dict = law if isinstance(law, dict) else {}
            document_id = str(law_dict.get("document_id") or "")
            document_name = str(law_dict.get("document_name") or "")
            content_is_null = law_dict.get("content") is None
            total_entries += 1
            if content_is_null:
                content_null_entries += 1
                row_has_null_content = True

            document_key = document_name or document_id
            if not document_key:
                continue

            if document_id:
                row_document_ids.add(document_id)
            row_document_names.add(document_key)
            item = document_stats.get(document_key)
            if item is None:
                item = {
                    "document_id": document_id,
                    "rows": 0,
                    "entries": 0,
                    "content_null": 0,
                    "content_not_null": 0,
                }
                document_stats[document_key] = item
            item["entries"] = int(item["entries"]) + 1
            if content_is_null:
                item["content_null"] = int(item["content_null"]) + 1
            else:
                item["content_not_null"] = int(item["content_not_null"]) + 1

        for document_key in row_document_names:
            item = document_stats.get(document_key)
            if item is not None:
                item["rows"] = int(item["rows"]) + 1

        if row_has_null_content:
            rows_with_any_null_content += 1

        laws_key = str(len(laws))
        laws_per_row[laws_key] = laws_per_row.get(laws_key, 0) + 1
        documents_key = str(len(row_document_ids))
        documents_per_row[documents_key] = documents_per_row.get(documents_key, 0) + 1

    return {
        "source_file": str(source_file),
        "total_rows": len(rows),
        "category": dict(sorted(category_counts.items())),
        "source": dict(sorted(source_counts.items())),
        "document": document_stats,
        "relevant_laws": {
            "total_entries": total_entries,
            "content_null_entries": content_null_entries,
            "content_not_null_entries": total_entries - content_null_entries,
            "rows_with_any_null_content": rows_with_any_null_content,
            "rows_with_all_content_not_null": len(rows) - rows_with_any_null_content,
            "laws_per_row": dict(
                sorted(laws_per_row.items(), key=lambda item: int(item[0]))
            ),
            "distinct_documents_per_row": dict(
                sorted(documents_per_row.items(), key=lambda item: int(item[0]))
            ),
        },
    }


def save_jsonl_rows(
    output_dir: Path, file_name: str, rows: list[dict[str, object]]
) -> Path:
    """Lưu danh sách row ra file JSONL.

    Args:
        output_dir: Thư mục output.
        file_name: Tên file output.
        rows: Danh sách row.

    Returns:
        Đường dẫn file đã lưu.
    """
    return FileUtil.save_jsonl_file(data=rows, dir=output_dir, file_name=file_name)


def save_stats(output_dir: Path, file_name: str, stats: dict[str, object]) -> Path:
    """Lưu thống kê ra file JSON.

    Args:
        output_dir: Thư mục output.
        file_name: Tên file output.
        stats: Dữ liệu thống kê.

    Returns:
        Đường dẫn file đã lưu.
    """
    return FileUtil.save_json_object(data=stats, dir=output_dir, file_name=file_name)


def parse_args() -> argparse.Namespace:
    """Phân tích tham số dòng lệnh.

    Returns:
        Namespace tham số CLI.
    """
    parser = argparse.ArgumentParser(
        description="Gộp và phân loại batch Legal QA BLDS/HNGĐ."
    )
    parser.add_argument(
        "batch_dir",
        nargs="?",
        default=str(DEFAULT_BATCH_DIR),
        help="Thư mục chứa batch JSONL.",
    )
    parser.add_argument(
        "output_dir",
        nargs="?",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Thư mục lưu file output.",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy pipeline gộp, phân loại và enrich Legal QA.

    Returns:
        Mã thoát 0 khi chạy thành công.

    Raises:
        FileNotFoundError: Khi batch dir không tồn tại.
        ValueError: Khi dữ liệu batch không hợp lệ.
    """
    load_dotenv(dotenv_path=BACKEND_DIR / ".env")
    args = parse_args()
    batch_dir = Path(args.batch_dir)
    output_dir = Path(args.output_dir)
    if not batch_dir.is_absolute():
        batch_dir = (BACKEND_DIR / batch_dir).resolve()
    if not output_dir.is_absolute():
        output_dir = (BACKEND_DIR / output_dir).resolve()

    merged_rows, dedupe_stats = dedupe_rows(rows=read_batch_rows(batch_dir=batch_dir))
    merged_path = save_jsonl_rows(
        output_dir=output_dir, file_name=MERGED_FILE_NAME, rows=merged_rows
    )

    file1_candidates: list[dict[str, object]] = []
    file2_rows: list[dict[str, object]] = []
    file3_rows: list[dict[str, object]] = []
    for row in merged_rows:
        label = classify_row(row=row)
        if label == "file1":
            file1_candidates.append(row)
        elif label == "file2":
            file2_rows.append(row)
        else:
            file3_rows.append(row)

    settings = get_settings()
    db = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )
    resolution_stats: dict[str, object] = {
        "occurrences": 0,
        "resolved_occurrences": 0,
        "unresolved_occurrences": 0,
        "unresolved_refs": [],
    }
    file1_rows: list[dict[str, object]] = []
    moved_rows: list[dict[str, object]] = []
    try:
        resolver = GraphCitationResolver(repository=LegalGraphRepository(db=db))
        for row in file1_candidates:
            output_row, moved = build_file1_row(
                row=row, resolver=resolver, resolution_stats=resolution_stats
            )
            if moved or output_row is None:
                moved_rows.append(row)
                file2_rows.append(row)
            else:
                file1_rows.append(output_row)
    finally:
        db.close()

    file1_path = save_jsonl_rows(
        output_dir=output_dir, file_name=FILE1_NAME, rows=file1_rows
    )
    file2_path = save_jsonl_rows(
        output_dir=output_dir, file_name=FILE2_NAME, rows=file2_rows
    )
    file3_path = save_jsonl_rows(
        output_dir=output_dir, file_name=FILE3_NAME, rows=file3_rows
    )

    stats: dict[str, object] = {
        **collect_file1_stats(rows=file1_rows, source_file=file1_path),
        "pipeline": {
            "merged_rows": dedupe_stats["total_merged_rows"],
            "duplicate_rows_removed": dedupe_stats["duplicate_rows_removed"],
            "distinct_ids": dedupe_stats["distinct_ids"],
            "file1_before_resolution": len(file1_candidates),
            "file1_after_resolution": len(file1_rows),
            "moved_to_file2": len(moved_rows),
            "file2_rows": len(file2_rows),
            "file3_rows": len(file3_rows),
        },
    }
    stats_path = save_stats(
        output_dir=output_dir, file_name=STATS_FILE_NAME, stats=stats
    )

    logger.info("Build legal QA civil/family done | stats=%s", stats)
    print("=== LEGAL QA CIVIL/FAMILY ===")
    print(f"merged: {merged_path}")
    print(f"file1: {file1_path} ({len(file1_rows)})")
    print(f"file2: {file2_path} ({len(file2_rows)})")
    print(f"file3: {file3_path} ({len(file3_rows)})")
    print(f"stats: {stats_path}")
    print(f"moved_to_file2: {len(moved_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
