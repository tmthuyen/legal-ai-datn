"""
export_graph_hierarchy.py
Export toàn bộ cây phân cấp pháp luật trong Knowledge Graph ra file JSON.

Mỗi phần tử trong `documents` là một văn bản (Document) kèm toàn bộ con cháu
theo quan hệ CONTAINS: Part -> Chapter -> Section -> SubSection -> Article ->
Clause -> Point. Cây được dựng client-side từ `parent_id`, không sửa logic src/.

Chạy (từ thư mục `backend/`):
    python scripts/export_graph_hierarchy.py [output_json]

Mặc định output: data/graph_hierarchy.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Optional

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.common.constants import (
    FROM_ROMAN_TO_NUMBER,
    VIETNAMESE_ORDINALS,
    LegalHierarchyLabels,
)
from src.graph.graph_repository import LegalGraphRepository
from src.graph.graph_service import LegalGraphService
from src.graph.neo4j_client import Neo4jClient

DEFAULT_OUTPUT_FILE = "data/graph_hierarchy.json"
DEFAULT_NODE_LIMIT = 20000
TEXT_PREVIEW_LIMIT = 200

HIERARCHY_ORDER = {
    LegalHierarchyLabels.Document: 0,
    LegalHierarchyLabels.Part: 1,
    LegalHierarchyLabels.Chapter: 2,
    LegalHierarchyLabels.Section: 3,
    LegalHierarchyLabels.SubSection: 4,
    LegalHierarchyLabels.Article: 5,
    LegalHierarchyLabels.Clause: 6,
    LegalHierarchyLabels.Point: 7,
}

LETTER_ORDER = "aăâbcdđeêghiklmnoôơpqrstuưvxy"


def parse_args() -> argparse.Namespace:
    """Parse tham số CLI: đường dẫn file JSON output (tùy chọn)."""
    parser = argparse.ArgumentParser(
        description="Export cây phân cấp Document -> ... -> Point ra JSON."
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=DEFAULT_OUTPUT_FILE,
        help=f"File JSON output (mặc định: {DEFAULT_OUTPUT_FILE}).",
    )
    parser.add_argument(
        "--node-limit",
        type=int,
        default=DEFAULT_NODE_LIMIT,
        help=f"Giới hạn số node LegalNode lấy từ graph (mặc định: {DEFAULT_NODE_LIMIT}).",
    )
    return parser.parse_args()


def resolve_output_path(output_file: str) -> Path:
    """Chuẩn hóa đường dẫn output, relative từ backend nếu không phải absolute."""
    path = Path(output_file)
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return path


def is_document_node(node: dict[str, Any]) -> bool:
    """Kiểm tra node có phải Document dựa trên labels."""
    return LegalHierarchyLabels.Document in (node.get("labels") or [])


def resolve_label(node: dict[str, Any]) -> str:
    """Lấy nhãn phân cấp của node, bỏ nhãn kỹ thuật LegalNode."""
    labels = node.get("labels") or []
    for label in labels:
        if label in HIERARCHY_ORDER:
            return label
    for label in labels:
        if label != "LegalNode":
            return label
    return "Unknown"


def number_sort_key(value: Any) -> tuple[int, Any]:
    """Sinh khóa sắp xếp cho `number` với kiểu int/str không nhất quán."""
    if value is None:
        return (9, "")
    if isinstance(value, bool):
        return (0, int(value))
    if isinstance(value, (int, float)):
        return (0, float(value))

    text = str(value).strip()
    if not text:
        return (9, "")
    if text.isdigit():
        return (0, int(text))

    upper = text.upper()
    if upper in FROM_ROMAN_TO_NUMBER:
        return (1, FROM_ROMAN_TO_NUMBER[upper])

    lower = text.lower()
    if lower in VIETNAMESE_ORDINALS:
        return (2, VIETNAMESE_ORDINALS[lower])

    if len(lower) == 1 and lower in LETTER_ORDER:
        return (3, LETTER_ORDER.index(lower))

    return (4, lower)


def node_sort_key(node: dict[str, Any]) -> tuple[int, Any, str]:
    """Khóa sắp xếp con theo cấp phân cấp rồi tới số hiệu."""
    label_rank = HIERARCHY_ORDER.get(node.get("label"), 99)
    return (label_rank, number_sort_key(node.get("number")), node.get("node_id") or "")


def text_preview(node: dict[str, Any]) -> Optional[str]:
    """Lấy preview nội dung ngắn từ `text` hoặc `full_text`."""
    content = node.get("text") or node.get("full_text")
    if not isinstance(content, str):
        return None
    content = content.strip()
    if not content:
        return None
    return content[:TEXT_PREVIEW_LIMIT]


def make_document_root(document: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hóa một Document node thành root của cây."""
    node_id = document.get("node_id") or document.get("document_id")
    return {
        "node_id": node_id,
        "document_id": document.get("document_id") or node_id,
        "label": LegalHierarchyLabels.Document,
        "number": document.get("number"),
        "title": document.get("title") or document.get("ten_van_ban"),
        "document_type": document.get("document_type") or document.get("loai_van_ban"),
        "effective_from": document.get("effective_from"),
        "effective_to": document.get("effective_to"),
        "status": document.get("status"),
        "parent_id": None,
        "text_preview": None,
        "depth": 0,
        "children": [],
    }


def make_tree_node(node: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hóa một node phân cấp thành node của cây."""
    return {
        "node_id": node.get("node_id"),
        "document_id": node.get("document_id"),
        "label": resolve_label(node),
        "number": node.get("number"),
        "title": node.get("title"),
        "parent_id": node.get("parent_id"),
        "text_preview": text_preview(node),
        "depth": 0,
        "children": [],
    }


def has_parent_cycle(
    node_id: str, parent_id: str, nodes_by_id: dict[str, dict[str, Any]]
) -> bool:
    """Phát hiện chu trình nếu gắn node vào parent_id."""
    seen = {node_id}
    current = parent_id
    while current:
        if current in seen:
            return True
        seen.add(current)
        parent = nodes_by_id.get(current)
        if parent is None:
            return False
        current = parent.get("parent_id")
    return False


def resolve_document_id(
    node: dict[str, Any],
    nodes_by_id: dict[str, dict[str, Any]],
    document_ids: set[str],
) -> Optional[str]:
    """Tìm document_id gốc bằng cách đi ngược chuỗi parent_id."""
    current: Optional[dict[str, Any]] = node
    seen: set[str] = set()
    while current:
        node_id = current.get("node_id")
        if not node_id or node_id in seen:
            return None
        seen.add(node_id)

        document_id = current.get("document_id")
        if document_id in document_ids:
            return document_id

        parent_id = current.get("parent_id")
        if parent_id in document_ids:
            return parent_id

        current = nodes_by_id.get(parent_id)

    return None


def build_trees(
    all_documents: list[dict[str, Any]],
    all_nodes: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Dựng map node và cây con từ danh sách Document + LegalNode."""
    nodes_by_id: dict[str, dict[str, Any]] = {}
    document_roots: dict[str, dict[str, Any]] = {}

    for document in all_documents:
        root = make_document_root(document)
        if not root["node_id"]:
            continue
        nodes_by_id[root["node_id"]] = root
        document_roots[root["node_id"]] = root

    tree_nodes: list[dict[str, Any]] = []
    for node in all_nodes:
        node_id = node.get("node_id")
        if not node_id:
            continue
        if is_document_node(node):
            if node_id not in document_roots:
                root = make_document_root(node)
                nodes_by_id[node_id] = root
                document_roots[node_id] = root
            continue
        tree_node = make_tree_node(node)
        nodes_by_id[node_id] = tree_node
        tree_nodes.append(tree_node)

    orphans: list[dict[str, Any]] = []
    for tree_node in tree_nodes:
        parent_id = tree_node.get("parent_id")
        parent = nodes_by_id.get(parent_id) if parent_id else None
        if (
            parent is None
            or parent is tree_node
            or has_parent_cycle(tree_node["node_id"], parent_id, nodes_by_id)
        ):
            orphans.append(tree_node)
            continue
        parent["children"].append(tree_node)

    return nodes_by_id, document_roots, orphans


def attach_orphans(
    orphans: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    document_roots: dict[str, dict[str, Any]],
) -> int:
    """Gắn các node mồ côi vào Document gốc và trả về số node đã gắn."""
    if not orphans:
        return 0

    document_ids = set(document_roots)
    unknown_root: Optional[dict[str, Any]] = None

    for orphan in orphans:
        orphan["orphan"] = True
        document_id = resolve_document_id(orphan, nodes_by_id, document_ids)
        root = document_roots.get(document_id) if document_id else None
        if root is None:
            if unknown_root is None:
                unknown_root = {
                    "node_id": "_UNKNOWN",
                    "document_id": None,
                    "label": LegalHierarchyLabels.Document,
                    "number": None,
                    "title": "Không xác định văn bản",
                    "document_type": None,
                    "effective_from": None,
                    "effective_to": None,
                    "status": None,
                    "parent_id": None,
                    "text_preview": None,
                    "depth": 0,
                    "orphan": True,
                    "children": [],
                }
                document_roots["_UNKNOWN"] = unknown_root
            root = unknown_root
        root["children"].append(orphan)

    return len(orphans)


def finalize_tree(
    node: dict[str, Any],
    depth: int,
    label_counter: Counter,
) -> tuple[int, int]:
    """Gán depth, sắp xếp con và đếm node/depth lớn nhất của một cây."""
    node["depth"] = depth
    node["children"].sort(key=node_sort_key)
    label_counter[node.get("label") or "Unknown"] += 1

    node_count = 1
    max_depth = depth
    for child in node["children"]:
        child_count, child_depth = finalize_tree(child, depth + 1, label_counter)
        node_count += child_count
        max_depth = max(max_depth, child_depth)
    return node_count, max_depth


def main() -> None:
    """Đọc graph, dựng cây phân cấp theo Document và ghi file JSON."""
    load_dotenv(BACKEND_DIR / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = parse_args()
    if args.node_limit <= 0:
        raise ValueError("--node-limit phải > 0")

    output_path = resolve_output_path(args.output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total_start = perf_counter()
    client = Neo4jClient()
    try:
        graph_service = LegalGraphService(repository=LegalGraphRepository(db=client))
        fetch_start = perf_counter()
        all_documents = graph_service.get_all_documents()
        all_nodes = graph_service.get_all_legal_nodes(limit=args.node_limit)
        fetch_ms = (perf_counter() - fetch_start) * 1000

        nodes_by_id, document_roots, orphans = build_trees(all_documents, all_nodes)
        orphan_count = attach_orphans(orphans, nodes_by_id, document_roots)

        label_counter: Counter = Counter()
        documents: list[dict[str, Any]] = []
        logs: list[str] = []

        for document_id in sorted(document_roots):
            document_start = perf_counter()
            root = document_roots[document_id]
            node_count, max_depth = finalize_tree(
                root, depth=0, label_counter=label_counter
            )
            document_ms = (perf_counter() - document_start) * 1000
            documents.append(
                {
                    "document_id": root.get("document_id") or document_id,
                    "title": root.get("title"),
                    "document_type": root.get("document_type"),
                    "status": root.get("status"),
                    "node_count": node_count,
                    "max_depth": max_depth,
                    "elapsed_ms": round(document_ms, 2),
                    "children": root["children"],
                }
            )
            logs.append(
                f"  {document_id:<20} nodes={node_count:<5} "
                f"depth={max_depth} {document_ms:.1f}ms"
            )

        total_nodes = sum(document["node_count"] for document in documents)
        max_depth = max((document["max_depth"] for document in documents), default=0)
        total_elapsed_ms = (perf_counter() - total_start) * 1000

        result = {
            "config": {
                "output_file": str(output_path),
                "node_limit": args.node_limit,
                "text_preview_limit": TEXT_PREVIEW_LIMIT,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
            "summary": {
                "documents": len(documents),
                "nodes_including_documents": total_nodes,
                "nodes": total_nodes - len(documents),
                "nodes_by_label": dict(sorted(label_counter.items())),
                "max_depth": max_depth,
                "orphans": orphan_count,
                "fetch_ms": round(fetch_ms, 2),
                "elapsed_ms": round(total_elapsed_ms, 2),
            },
            "documents": documents,
        }
    finally:
        client.close()

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2, default=str)

    print("Graph hierarchy export")
    for line in logs:
        print(line)
    summary = result["summary"]
    print("-" * 60)
    print(f"Documents       : {summary['documents']}")
    print(f"Nodes           : {summary['nodes']}")
    print(f"Nodes by label  : {summary['nodes_by_label']}")
    print(f"Max depth       : {summary['max_depth']}")
    print(f"Orphans         : {summary['orphans']}")
    print(f"Fetch ms        : {summary['fetch_ms']}")
    print(f"Total elapsed ms: {summary['elapsed_ms']}")
    print(f"Saved           : {output_path}")


if __name__ == "__main__":
    main()
