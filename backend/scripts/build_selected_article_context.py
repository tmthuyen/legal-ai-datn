r"""Dựng context đầy đủ cho các Article được chọn trong file selection.

Script đọc danh sách Điều được chọn, resolve Article trong `nodes.json`, flatten
toàn bộ Clause/Point con cháu, gom node ngoại lệ/tham chiếu từ rules mới và
quan hệ graph, rồi ghi ra file context dùng cho sinh QA thường.

Ví dụ chạy từ thư mục `backend/`:

    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe scripts\build_selected_article_context.py

Mặc định ghi ra:

    backend/data/processed/qa_selected_article_context.json
"""

from __future__ import annotations

import argparse
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(
    name="build_selected_article_context",
    filename="build_selected_article_context.log",
)

BACKEND_DIR = FileUtil.get_project_root()
DEFAULT_SELECTION_PATH = (
    BACKEND_DIR / "data" / "public" / "cac_dieu_luat_lua_chon.json"
)
DEFAULT_NODES_PATH = BACKEND_DIR / "data" / "processed" / "nodes.json"
DEFAULT_RELATIONS_PATH = BACKEND_DIR / "data" / "processed" / "relations.json"
DEFAULT_RULES_DIR = BACKEND_DIR / "data" / "rules"
DEFAULT_DOCUMENTS_CONFIG_PATH = BACKEND_DIR / "data" / "documents_config.json"
DEFAULT_OUTPUT_PATH = (
    BACKEND_DIR / "data" / "processed" / "qa_selected_article_context.json"
)

EXCEPTION_RELATIONS = frozenset({"EXCEPTION_REFERENCE"})
REFERENCE_RELATIONS = frozenset(
    {
        "RELATED_PROVISION",
        "PREREQUISITE_CONDITION",
        "CONSEQUENCE_OF_VIOLATION",
        "REQUIRES_STATUTORY_GROUND",
    }
)
GRAPH_REFERENCE_RELATIONS = frozenset({"REFERENCES", "IMPLEMENTS", "INTERPRETED_BY"})

DOCUMENT_NAME_FALLBACK = {
    "bộ luật dân sự 91/2015/qh13": "BLDS_2015",
    "luật hôn nhân và gia đình 52/2014/qh13": "LUAT_HNGD_2014",
}

NODE_TYPE_ORDER = {
    "Document": 0,
    "Part": 1,
    "Chapter": 2,
    "Section": 3,
    "SubSection": 4,
    "Article": 5,
    "Clause": 6,
    "Point": 7,
}


def _normalize_text(value: Any) -> str:
    """Chuẩn hóa chuỗi để so khớp tên văn bản."""
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _fold_text(value: Any) -> str:
    """Bỏ dấu tiếng Việt để sort số/điểm ổn định."""
    normalized = unicodedata.normalize("NFD", str(value or "").lower())
    without_marks = "".join(
        char for char in normalized if unicodedata.category(char) != "Mn"
    )
    return without_marks.replace("đ", "d")


def _get_node_type(node: dict[str, Any]) -> str:
    """Lấy loại node từ field `type`/`label` hoặc `labels`."""
    for key in ("type", "label"):
        value = node.get(key)
        if isinstance(value, str) and value and value != "LegalNode":
            return value
    labels = node.get("labels")
    if isinstance(labels, list):
        for label in labels:
            if isinstance(label, str) and label and label != "LegalNode":
                return label
    return ""


def _load_json(path: Path) -> Any:
    """Đọc file JSON UTF-8."""
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {path}")
    return FileUtil.load_json_file(file_path=path)


def _load_documents_config(path: Path) -> list[dict[str, Any]]:
    """Đọc cấu hình documents nếu file tồn tại."""
    if not path.exists():
        LOGGER.warning("Không tìm thấy documents config: %s", path)
        return []
    data = _load_json(path)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        documents = data.get("documents")
        if isinstance(documents, list):
            return [item for item in documents if isinstance(item, dict)]
    return []


def resolve_document_id(
    document_name: str,
    documents_config: list[dict[str, Any]],
) -> str | None:
    """Map tên văn bản trong selection sang document_id."""
    normalized_name = _normalize_text(document_name)
    for item in documents_config:
        document_id = str(item.get("document_id") or "").strip()
        metadata = item.get("metadata")
        meta = metadata if isinstance(metadata, dict) else {}
        candidates = [
            document_id,
            meta.get("ten_van_ban"),
            *(item.get("aliases") or []),
        ]
        for candidate in candidates:
            if candidate and _normalize_text(candidate) == normalized_name:
                return document_id or None

    for item in documents_config:
        document_id = str(item.get("document_id") or "").strip()
        metadata = item.get("metadata")
        meta = metadata if isinstance(metadata, dict) else {}
        so_hieu = _normalize_text(meta.get("so_hieu"))
        if so_hieu and so_hieu in normalized_name:
            return document_id or None

    fallback = DOCUMENT_NAME_FALLBACK.get(normalized_name)
    if fallback:
        return fallback
    return None


def parse_article_number(article_label: Any) -> int | None:
    """Trích số Điều từ chuỗi như `Điều 21` hoặc số nguyên."""
    if isinstance(article_label, int):
        return article_label
    if not isinstance(article_label, str):
        return None
    match = re.search(r"(\d+)", article_label)
    if not match:
        return None
    return int(match.group(1))


def _build_article_index(
    nodes: list[dict[str, Any]],
) -> dict[tuple[str, int], dict[str, Any]]:
    """Index Article theo (document_id, số Điều)."""
    index: dict[tuple[str, int], dict[str, Any]] = {}
    for node in nodes:
        if _get_node_type(node) != "Article":
            continue
        document_id = str(node.get("document_id") or "").strip()
        number = parse_article_number(node.get("number"))
        if not document_id or number is None:
            continue
        index[(document_id, number)] = node
    return index


def _build_children_index(
    nodes: list[dict[str, Any]],
) -> dict[str, list[str]]:
    """Index node_id con theo parent_id."""
    children_by_parent: dict[str, list[str]] = defaultdict(list)
    for node in nodes:
        node_id = node.get("node_id")
        parent_id = node.get("parent_id")
        if isinstance(node_id, str) and node_id and isinstance(parent_id, str):
            if parent_id:
                children_by_parent[parent_id].append(node_id)
    return dict(children_by_parent)


def _build_owner_article_resolver(
    nodes_index: dict[str, dict[str, Any]],
):
    """Tạo hàm resolve node_id về Article gần nhất qua parent_id."""
    cache: dict[str, str | None] = {}

    def resolve(node_id: str | None) -> str | None:
        if not node_id:
            return None
        if node_id in cache:
            return cache[node_id]
        visited: set[str] = set()
        current_id: str | None = node_id
        owner_id: str | None = None
        while current_id and current_id not in visited:
            visited.add(current_id)
            node = nodes_index.get(current_id)
            if not isinstance(node, dict):
                break
            if _get_node_type(node) == "Article":
                owner_id = current_id
                break
            parent_id = node.get("parent_id")
            current_id = parent_id if isinstance(parent_id, str) else None
        cache[node_id] = owner_id
        return owner_id

    return resolve


def _sort_key_for_node(
    node_id: str,
    nodes_index: dict[str, dict[str, Any]],
) -> tuple[int, int, str, str]:
    """Khóa sort node theo loại, số Điều/Khoản và ký hiệu Điểm."""
    node = nodes_index.get(node_id, {})
    node_type = _get_node_type(node)
    type_order = NODE_TYPE_ORDER.get(node_type, 99)
    number = node.get("number")
    if isinstance(number, int):
        number_order = 0
        value = f"{number:05d}"
    elif isinstance(number, str) and number.strip().isdigit():
        number_order = 0
        value = f"{int(number.strip()):05d}"
    else:
        number_order = 1
        value = _fold_text(number)
    return (type_order, number_order, value, node_id)


def _sorted_child_ids(
    parent_id: str,
    children_by_parent: dict[str, list[str]],
    nodes_index: dict[str, dict[str, Any]],
) -> list[str]:
    """Lấy danh sách node con đã sort."""
    child_ids = [
        child_id
        for child_id in children_by_parent.get(parent_id, [])
        if child_id in nodes_index
    ]
    return sorted(
        child_ids,
        key=lambda child_id: _sort_key_for_node(child_id, nodes_index),
    )


def _flatten_subtree(
    root_id: str,
    children_by_parent: dict[str, list[str]],
    nodes_index: dict[str, dict[str, Any]],
) -> list[str]:
    """Flatten cây con theo thứ tự DFS, root đứng đầu."""
    if root_id not in nodes_index:
        return []
    ordered: list[str] = []
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visited or node_id not in nodes_index:
            return
        visited.add(node_id)
        ordered.append(node_id)
        for child_id in _sorted_child_ids(
            parent_id=node_id,
            children_by_parent=children_by_parent,
            nodes_index=nodes_index,
        ):
            visit(child_id)

    visit(root_id)
    return ordered


def _build_tree(
    root_id: str,
    children_by_parent: dict[str, list[str]],
    nodes_index: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Dựng cây node lồng nhau từ root_id."""

    def build(node_id: str, visited: set[str]) -> dict[str, Any]:
        visited.add(node_id)
        node = nodes_index.get(node_id, {})
        children = [
            build(child_id, visited)
            for child_id in _sorted_child_ids(
                parent_id=node_id,
                children_by_parent=children_by_parent,
                nodes_index=nodes_index,
            )
            if child_id not in visited
        ]
        return {
            "node": node,
            "children": children,
        }

    return build(root_id, set())


def _build_citation(
    node: dict[str, Any],
    nodes_index: dict[str, dict[str, Any]],
    document_names: dict[str, str],
) -> str:
    """Tạo citation ngắn từ loại node, số và tên văn bản."""
    parts: list[str] = []
    point_number: Any = None
    clause_number: Any = None
    article_number: Any = None
    current_id = node.get("node_id")
    visited: set[str] = set()

    while isinstance(current_id, str) and current_id and current_id not in visited:
        visited.add(current_id)
        current = nodes_index.get(current_id)
        if not isinstance(current, dict):
            break
        current_type = _get_node_type(current)
        if current_type == "Point" and point_number is None:
            point_number = current.get("number")
        elif current_type == "Clause" and clause_number is None:
            clause_number = current.get("number")
        elif current_type == "Article":
            article_number = current.get("number")
            break
        parent_id = current.get("parent_id")
        current_id = parent_id if isinstance(parent_id, str) else None

    if point_number is not None:
        parts.append(f"Điểm {point_number}")
    if clause_number is not None:
        parts.append(f"Khoản {clause_number}")
    if article_number is not None:
        parts.append(f"Điều {article_number}")

    document_id = str(node.get("document_id") or "").strip()
    document_name = document_names.get(document_id, document_id)
    if document_name:
        parts.append(document_name)
    return " ".join(parts)


def _serialize_node(
    node: dict[str, Any],
    nodes_index: dict[str, dict[str, Any]],
    document_names: dict[str, str],
) -> dict[str, Any]:
    """Chuẩn hóa một node để đưa vào file context."""
    node_type = _get_node_type(node)
    if node_type == "Article":
        content = node.get("full_text") or node.get("text") or ""
    else:
        content = node.get("text") or node.get("full_text") or ""
    return {
        "node_id": node.get("node_id"),
        "document_id": node.get("document_id"),
        "type": node_type,
        "number": node.get("number"),
        "title": node.get("title"),
        "parent_id": node.get("parent_id"),
        "text": node.get("text"),
        "full_text": node.get("full_text"),
        "content": str(content).strip(),
        "citation": _build_citation(
            node=node,
            nodes_index=nodes_index,
            document_names=document_names,
        ),
    }


def _serialize_tree(
    tree_item: dict[str, Any],
    nodes_index: dict[str, dict[str, Any]],
    document_names: dict[str, str],
) -> dict[str, Any]:
    """Chuẩn hóa cây node đệ quy."""
    serialized = _serialize_node(
        node=tree_item["node"],
        nodes_index=nodes_index,
        document_names=document_names,
    )
    serialized["children"] = [
        _serialize_tree(
            tree_item=child,
            nodes_index=nodes_index,
            document_names=document_names,
        )
        for child in tree_item.get("children", [])
    ]
    return serialized


def _load_rules(rules_dir: Path) -> list[dict[str, Any]]:
    """Đọc toàn bộ rule từ các file JSON trực tiếp trong rules_dir."""
    rules: list[dict[str, Any]] = []
    if not rules_dir.exists():
        raise FileNotFoundError(f"Không tìm thấy thư mục rules: {rules_dir}")
    for path in sorted(rules_dir.glob("*.json")):
        data = _load_json(path)
        entries: list[Any] = []
        if isinstance(data, list):
            entries = data
        elif isinstance(data, dict) and isinstance(data.get("rules"), list):
            entries = data["rules"]
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rule = entry.get("rule") if isinstance(entry.get("rule"), dict) else entry
            if isinstance(rule, dict):
                rules.append(rule)
    return rules


def _serialize_rule_summary(rule: dict[str, Any]) -> dict[str, Any]:
    """Tóm tắt rule để lưu kèm context Article."""
    source = rule.get("source")
    source_data = source if isinstance(source, dict) else {}
    meta = rule.get("meta")
    meta_data = meta if isinstance(meta, dict) else {}
    source_node_ids = source_data.get("node_ids")
    links = rule.get("links")
    unless = rule.get("unless")
    return {
        "rule_id": rule.get("id"),
        "kind": rule.get("kind"),
        "status": meta_data.get("status"),
        "description": meta_data.get("description"),
        "source_node_ids": (
            [item for item in source_node_ids if isinstance(item, str)]
            if isinstance(source_node_ids, list)
            else []
        ),
        "unless": unless if isinstance(unless, list) else [],
        "links": [item for item in links if isinstance(item, dict)]
        if isinstance(links, list)
        else [],
    }


def _display_path(path: Path) -> str:
    """Trả đường dẫn tương đối theo backend nếu có thể."""
    try:
        return path.resolve().relative_to(BACKEND_DIR.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _append_related_bundle(
    record: dict[str, Any],
    role: str,
    bundle: dict[str, Any],
    seen_keys: set[tuple[Any, ...]],
    linked_from_node_id: str,
    relation: str,
    rule_id: str | None,
    target_rule_id: str | None,
) -> None:
    """Thêm bundle ngoại lệ/tham chiếu vào record, có dedupe."""
    dedupe_key = (
        role,
        relation,
        bundle.get("root_node_id"),
        linked_from_node_id,
        rule_id,
        target_rule_id,
    )
    if dedupe_key in seen_keys:
        return
    seen_keys.add(dedupe_key)
    target_key = (
        "exception_context" if role == "exception" else "reference_context"
    )
    record[target_key].append(bundle)


def build_context(
    selection_path: Path,
    nodes_path: Path,
    relations_path: Path,
    rules_dir: Path,
    documents_config_path: Path,
) -> dict[str, Any]:
    """Dựng toàn bộ context cho các Article được chọn."""
    selection_data = _load_json(selection_path)
    if not isinstance(selection_data, list):
        raise ValueError("File selection phải là JSON array.")
    nodes_data = _load_json(nodes_path)
    if not isinstance(nodes_data, list):
        raise ValueError("File nodes phải là JSON array.")
    relations_data = _load_json(relations_path)
    if not isinstance(relations_data, list):
        raise ValueError("File relations phải là JSON array.")

    nodes = [item for item in nodes_data if isinstance(item, dict)]
    nodes_index: dict[str, dict[str, Any]] = {
        str(node["node_id"]): node
        for node in nodes
        if isinstance(node.get("node_id"), str) and node.get("node_id")
    }
    relations = [item for item in relations_data if isinstance(item, dict)]
    rules = _load_rules(rules_dir)
    documents_config = _load_documents_config(documents_config_path)

    document_names: dict[str, str] = {}
    for item in documents_config:
        document_id = str(item.get("document_id") or "").strip()
        metadata = item.get("metadata")
        meta = metadata if isinstance(metadata, dict) else {}
        if document_id:
            document_names[document_id] = str(
                meta.get("ten_van_ban") or document_id
            )

    children_by_parent = _build_children_index(nodes)
    article_index = _build_article_index(nodes)
    resolve_owner_article = _build_owner_article_resolver(nodes_index)
    serialize_cache: dict[str, dict[str, Any]] = {}

    def serialize_node_by_id(node_id: str) -> dict[str, Any]:
        """Serialize node theo id, có cache."""
        if node_id in serialize_cache:
            return serialize_cache[node_id]
        serialized = _serialize_node(
            node=nodes_index[node_id],
            nodes_index=nodes_index,
            document_names=document_names,
        )
        serialize_cache[node_id] = serialized
        return serialized

    def build_bundle(
        root_node_id: str,
        role: str,
        relation: str,
        linked_from_node_id: str,
        rule_id: str | None,
        target_rule_id: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        """Tạo bundle root + con cháu cho một node liên quan."""
        flat_ids = _flatten_subtree(
            root_id=root_node_id,
            children_by_parent=children_by_parent,
            nodes_index=nodes_index,
        )
        serialized_nodes = [serialize_node_by_id(node_id) for node_id in flat_ids]
        return {
            "root_node_id": root_node_id,
            "role": role,
            "relation": relation,
            "linked_from_node_id": linked_from_node_id,
            "rule_id": rule_id,
            "target_rule_id": target_rule_id,
            "note": note,
            "nodes": serialized_nodes,
        }

    articles: list[dict[str, Any]] = []
    missing_articles: list[dict[str, Any]] = []
    selected_by_article_id: dict[str, dict[str, Any]] = {}
    primary_node_to_article: dict[str, str] = {}
    primary_ids_by_article: dict[str, set[str]] = {}

    for document_entry in selection_data:
        if not isinstance(document_entry, dict):
            continue
        document_name = str(document_entry.get("document_name") or "").strip()
        document_id = resolve_document_id(document_name, documents_config)
        if document_id and document_id not in document_names:
            document_names[document_id] = document_name
        article_entries = document_entry.get("articles")
        if not isinstance(article_entries, list):
            continue

        for article_entry in article_entries:
            if not isinstance(article_entry, dict):
                continue
            display = str(article_entry.get("article") or "").strip()
            article_number = parse_article_number(display)
            article_node = (
                article_index.get((document_id, article_number))
                if document_id and article_number is not None
                else None
            )
            if not isinstance(article_node, dict):
                missing_articles.append(
                    {
                        "document_name": document_name,
                        "document_id": document_id,
                        "article": display,
                        "article_number": article_number,
                    }
                )
                continue

            article_id = str(article_node["node_id"])
            if article_id in selected_by_article_id:
                continue
            tree = _build_tree(
                root_id=article_id,
                children_by_parent=children_by_parent,
                nodes_index=nodes_index,
            )
            flat_ids = _flatten_subtree(
                root_id=article_id,
                children_by_parent=children_by_parent,
                nodes_index=nodes_index,
            )
            primary_nodes = [
                serialize_node_by_id(node_id) for node_id in flat_ids
            ]
            root_node = primary_nodes[0] if primary_nodes else {}
            article_meta = {
                "node_id": article_id,
                "citation": root_node.get("citation") or "",
                "content": root_node.get("content") or "",
            }
            record = {
                "article_id": article_id,
                "node_id": article_id,
                "citation": article_meta["citation"],
                "content": article_meta["content"],
                "meta": article_meta,
                "document_id": document_id,
                "document_name": document_name
                or document_names.get(document_id or "", document_id or ""),
                "article_number": article_number,
                "display": display,
                "topic": article_entry.get("topic"),
                "description": article_entry.get("description"),
                "primary": {
                    "tree": [
                        _serialize_tree(
                            tree_item=tree,
                            nodes_index=nodes_index,
                            document_names=document_names,
                        )
                    ],
                    "nodes": primary_nodes,
                },
                "exception_context": [],
                "reference_context": [],
                "related_rules": [],
            }
            articles.append(record)
            selected_by_article_id[article_id] = record
            primary_ids_by_article[article_id] = set(flat_ids)
            for node_id in flat_ids:
                primary_node_to_article[node_id] = article_id

    seen_related_keys_by_article: dict[str, set[tuple[Any, ...]]] = defaultdict(set)
    seen_rule_ids_by_article: dict[str, set[str]] = defaultdict(set)
    missing_link_nodes: set[str] = set()

    for rule in rules:
        summary = _serialize_rule_summary(rule)
        rule_id = str(rule.get("id") or "")
        source = rule.get("source")
        source_data = source if isinstance(source, dict) else {}
        source_node_ids = source_data.get("node_ids")
        if not isinstance(source_node_ids, list):
            source_node_ids = []
        owner_article_ids: set[str] = set()
        for source_node_id in source_node_ids:
            if not isinstance(source_node_id, str):
                continue
            owner_id = resolve_owner_article(source_node_id)
            if owner_id in selected_by_article_id:
                owner_article_ids.add(owner_id)

        for owner_article_id in owner_article_ids:
            record = selected_by_article_id[owner_article_id]
            if rule_id and rule_id not in seen_rule_ids_by_article[owner_article_id]:
                seen_rule_ids_by_article[owner_article_id].add(rule_id)
                record["related_rules"].append(summary)

            links = rule.get("links")
            if not isinstance(links, list):
                continue
            for link in links:
                if not isinstance(link, dict):
                    continue
                relation = str(link.get("relation") or "").strip()
                if relation in EXCEPTION_RELATIONS:
                    role = "exception"
                elif relation in REFERENCE_RELATIONS:
                    role = "reference"
                else:
                    continue
                target_node_id = link.get("source_node_id")
                if not isinstance(target_node_id, str) or not target_node_id:
                    continue
                if target_node_id not in nodes_index:
                    missing_link_nodes.add(target_node_id)
                    continue
                if target_node_id in primary_ids_by_article[owner_article_id]:
                    continue
                linked_from_node_id = str(source_node_ids[0]) if source_node_ids else ""
                for source_node_id in source_node_ids:
                    if isinstance(source_node_id, str) and source_node_id in nodes_index:
                        linked_from_node_id = source_node_id
                        break
                bundle = build_bundle(
                    root_node_id=target_node_id,
                    role=role,
                    relation=relation,
                    linked_from_node_id=linked_from_node_id,
                    rule_id=rule_id or None,
                    target_rule_id=str(link.get("rule_id") or "") or None,
                    note=str(link.get("note") or "").strip() or None,
                )
                _append_related_bundle(
                    record=record,
                    role=role,
                    bundle=bundle,
                    seen_keys=seen_related_keys_by_article[owner_article_id],
                    linked_from_node_id=linked_from_node_id,
                    relation=relation,
                    rule_id=rule_id or None,
                    target_rule_id=bundle["target_rule_id"],
                )

    for relation_item in relations:
        relation_type = str(relation_item.get("type") or "").strip()
        if relation_type not in GRAPH_REFERENCE_RELATIONS:
            continue
        source_id = relation_item.get("source_id")
        target_id = relation_item.get("target_id")
        if not isinstance(source_id, str) or not isinstance(target_id, str):
            continue
        owner_article_id = primary_node_to_article.get(source_id)
        if not owner_article_id:
            continue
        if target_id not in nodes_index:
            missing_link_nodes.add(target_id)
            continue
        if target_id in primary_ids_by_article[owner_article_id]:
            continue
        record = selected_by_article_id[owner_article_id]
        bundle = build_bundle(
            root_node_id=target_id,
            role="reference",
            relation=relation_type,
            linked_from_node_id=source_id,
            rule_id=None,
            target_rule_id=None,
            note=str(relation_item.get("evidence") or "").strip() or None,
        )
        _append_related_bundle(
            record=record,
            role="reference",
            bundle=bundle,
            seen_keys=seen_related_keys_by_article[owner_article_id],
            linked_from_node_id=source_id,
            relation=relation_type,
            rule_id=None,
            target_rule_id=None,
        )

    exception_node_ids: set[str] = set()
    reference_node_ids: set[str] = set()
    total_exception_relations = 0
    total_reference_relations = 0
    total_related_rules = 0
    total_primary_nodes = 0

    for record in articles:
        primary_nodes = record["primary"]["nodes"]
        total_primary_nodes += len(primary_nodes)
        total_exception_relations += len(record["exception_context"])
        total_reference_relations += len(record["reference_context"])
        total_related_rules += len(record["related_rules"])
        for bundle in record["exception_context"]:
            for node in bundle.get("nodes", []):
                node_id = node.get("node_id")
                if isinstance(node_id, str):
                    exception_node_ids.add(node_id)
        for bundle in record["reference_context"]:
            for node in bundle.get("nodes", []):
                node_id = node.get("node_id")
                if isinstance(node_id, str):
                    reference_node_ids.add(node_id)

    stats = {
        "selected_articles": len(articles) + len(missing_articles),
        "resolved_articles": len(articles),
        "missing_articles": missing_articles,
        "total_primary_nodes": total_primary_nodes,
        "total_exception_relations": total_exception_relations,
        "total_exception_nodes": len(exception_node_ids),
        "total_reference_relations": total_reference_relations,
        "total_reference_nodes": len(reference_node_ids),
        "total_related_rules": total_related_rules,
        "missing_link_nodes": sorted(missing_link_nodes),
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": {
            "selection": _display_path(selection_path),
            "nodes": _display_path(nodes_path),
            "relations": _display_path(relations_path),
            "rules_dir": _display_path(rules_dir),
            "documents_config": _display_path(documents_config_path),
            "rule_count": len(rules),
        },
        "stats": stats,
        "articles": articles,
    }


def parse_args() -> argparse.Namespace:
    """Parse tham số CLI."""
    parser = argparse.ArgumentParser(
        description=(
            "Dựng context Article được chọn: flatten Clause/Point, gom ngoại lệ "
            "và tham chiếu từ rules/graph."
        )
    )
    parser.add_argument(
        "--selection",
        type=Path,
        default=DEFAULT_SELECTION_PATH,
        help="File danh sách Điều được chọn.",
    )
    parser.add_argument(
        "--nodes",
        type=Path,
        default=DEFAULT_NODES_PATH,
        help="File nodes.json.",
    )
    parser.add_argument(
        "--relations",
        type=Path,
        default=DEFAULT_RELATIONS_PATH,
        help="File relations.json.",
    )
    parser.add_argument(
        "--rules-dir",
        type=Path,
        default=DEFAULT_RULES_DIR,
        help="Thư mục chứa rule JSON.",
    )
    parser.add_argument(
        "--documents-config",
        type=Path,
        default=DEFAULT_DOCUMENTS_CONFIG_PATH,
        help="File documents_config.json.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="File JSON output.",
    )
    return parser.parse_args()


def main() -> None:
    """Entrypoint CLI."""
    args = parse_args()
    output_path = args.output.resolve()
    context = build_context(
        selection_path=args.selection.resolve(),
        nodes_path=args.nodes.resolve(),
        relations_path=args.relations.resolve(),
        rules_dir=args.rules_dir.resolve(),
        documents_config_path=args.documents_config.resolve(),
    )
    saved_path = FileUtil.save_json_object(
        data=context,
        dir=output_path.parent,
        file_name=output_path.name,
    )
    stats = context["stats"]
    LOGGER.info(
        "Đã dựng context: resolved=%s/%s primary_nodes=%s "
        "exception_relations=%s reference_relations=%s rules=%s",
        stats["resolved_articles"],
        stats["selected_articles"],
        stats["total_primary_nodes"],
        stats["total_exception_relations"],
        stats["total_reference_relations"],
        context["sources"]["rule_count"],
    )
    if stats["missing_articles"]:
        LOGGER.warning("Thiếu Article: %s", stats["missing_articles"])
    if stats["missing_link_nodes"]:
        LOGGER.warning("Thiếu node link: %s", stats["missing_link_nodes"])
    print(f"Đã ghi context: {saved_path}")
    print(f"Stats: {stats}")


if __name__ == "__main__":
    main()
