"""Xây dựng seed catalog từ rules set cho sinh QA.

Module này đọc rules set, gom theo Article và tạo danh sách candidate provisions.
"""

import re
from pathlib import Path
from typing import Literal, Optional

from src.common.custom_exception import CustomException
from src.generation.models import CandidateProvision, LegalHierarchy
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

DOCUMENT_NAMES: dict[str, str] = {
    "BLDS_2015": "Bộ luật Dân sự 2015",
    "LUAT_HNGD_2014": "Luật Hôn nhân và Gia đình 2014",
}

ARTICLE_ID_PATTERN = re.compile(r"^(.+?_D\d+)")

LOGGER = setup_logger(name="seed_catalog", filename="seed_catalog.log")


def load_rules_set(config_path: Path) -> dict[str, object]:
    """Đọc file rules set.

    Args:
        config_path: Đường dẫn file `rule_graph_context_all.json`.

    Returns:
        dict[str, object]: Dữ liệu rules set.

    Raises:
        CustomException: Khi file không tồn tại hoặc cấu trúc không hợp lệ.
    """
    if not config_path.exists():
        raise CustomException(
            message=f"Không tìm thấy rules set: {config_path}",
            status_code=404,
            error_code="RULES_SET_NOT_FOUND",
        )
    data = FileUtil.load_json_file(file_path=config_path)
    if not isinstance(data, dict):
        raise CustomException(
            message="Rules set phải là JSON object.",
            status_code=400,
            error_code="INVALID_RULES_SET",
        )
    rules = data.get("rules")
    if not isinstance(rules, list):
        raise CustomException(
            message="Rules set thiếu trường `rules` dạng list.",
            status_code=400,
            error_code="INVALID_RULES_SET",
        )
    return data


def load_nodes_index(nodes_path: Path) -> dict[str, dict[str, object]]:
    """Đọc nodes.json và lập index theo `node_id`.

    Args:
        nodes_path: Đường dẫn file nodes.

    Returns:
        dict[str, dict[str, object]]: Mapping node_id -> node.

    Raises:
        CustomException: Khi file không tồn tại hoặc cấu trúc không hợp lệ.
    """
    if not nodes_path.exists():
        raise CustomException(
            message=f"Không tìm thấy nodes file: {nodes_path}",
            status_code=404,
            error_code="NODES_FILE_NOT_FOUND",
        )
    data = FileUtil.load_json_file(file_path=nodes_path)
    if not isinstance(data, list):
        raise CustomException(
            message="Nodes file phải là JSON array.",
            status_code=400,
            error_code="INVALID_NODES_FILE",
        )
    index: dict[str, dict[str, object]] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        node_id = item.get("node_id")
        if isinstance(node_id, str) and node_id:
            index[node_id] = item
    return index


def extract_article_id(node_id: str) -> str:
    """Trích Article node_id từ một node_id bất kỳ.

    Args:
        node_id: Node ID.

    Returns:
        str: Article node_id.

    Raises:
        CustomException: Khi không trích được Article ID.
    """
    match = ARTICLE_ID_PATTERN.match(node_id)
    if not match:
        raise CustomException(
            message=f"Không thể trích Article ID từ node_id: {node_id}",
            status_code=400,
            error_code="INVALID_NODE_ID",
        )
    return match.group(1)


def get_document_name(document_id: str) -> str:
    """Lấy tên văn bản từ document_id.

    Args:
        document_id: Mã văn bản.

    Returns:
        str: Tên văn bản.
    """
    return DOCUMENT_NAMES.get(document_id, document_id)


def get_document_category(document_id: str) -> str:
    """Xác định category QA theo document.

    Args:
        document_id: Mã văn bản.

    Returns:
        str: Category theo schema QA.
    """
    if document_id == "LUAT_HNGD_2014":
        return "Hôn nhân - Gia đình"
    return "Dân sự"


def normalize_hierarchy(raw_hierarchy: object) -> LegalHierarchy:
    """Chuẩn hóa hierarchy về schema QA.

    Args:
        raw_hierarchy: Dữ liệu hierarchy thô.

    Returns:
        LegalHierarchy: Hierarchy đã chuẩn hóa.
    """
    if not isinstance(raw_hierarchy, dict):
        return LegalHierarchy()
    return LegalHierarchy(
        article=_normalize_scalar(raw_hierarchy.get("article")),
        clause=_normalize_scalar(raw_hierarchy.get("clause")),
        point=_normalize_scalar(raw_hierarchy.get("point")),
        section=_normalize_scalar(raw_hierarchy.get("section")),
        subsection=_normalize_scalar(raw_hierarchy.get("subsection")),
        part=_normalize_scalar(raw_hierarchy.get("part")),
        chapter=_normalize_scalar(raw_hierarchy.get("chapter")),
    )


def build_article_catalog(
    rules_set: dict[str, object],
    nodes_index: dict[str, dict[str, object]],
    include_pending_review: bool = True,
) -> list[dict[str, object]]:
    """Xây catalog theo Article từ rules set.

    Args:
        rules_set: Dữ liệu rules set.
        nodes_index: Index node_id -> node từ nodes.json.
        include_pending_review: Có bao gồm rule PENDING_REVIEW hay không.

    Returns:
        list[dict[str, object]]: Danh sách article catalog.
    """
    rules = rules_set.get("rules", [])
    grouped: dict[str, dict[str, object]] = {}

    for item in rules:
        if not isinstance(item, dict):
            continue
        rule = item.get("rule")
        if not isinstance(rule, dict):
            continue
        rule_id = str(rule.get("id", ""))
        meta = rule.get("meta") if isinstance(rule.get("meta"), dict) else {}
        status = str(meta.get("status", ""))
        if not include_pending_review and status == "PENDING_REVIEW":
            continue

        source = rule.get("source") if isinstance(rule.get("source"), dict) else {}
        source_node_ids = source.get("node_ids", [])
        if not isinstance(source_node_ids, list):
            source_node_ids = []

        related_nodes = item.get("related_nodes", [])
        if not isinstance(related_nodes, list):
            related_nodes = []

        article_ids = _collect_article_ids(
            source_node_ids=source_node_ids,
            related_nodes=related_nodes,
        )
        for article_id in article_ids:
            entry = grouped.setdefault(
                article_id,
                {
                    "article_id": article_id,
                    "document_id": article_id.split("_D", 1)[0],
                    "document_name": get_document_name(
                        document_id=article_id.split("_D", 1)[0]
                    ),
                    "category": get_document_category(
                        document_id=article_id.split("_D", 1)[0]
                    ),
                    "rule_ids": [],
                    "rule_statuses": [],
                    "source_node_ids": set(),
                    "related_nodes": [],
                },
            )
            rule_ids = entry["rule_ids"]
            rule_statuses = entry["rule_statuses"]
            source_ids = entry["source_node_ids"]
            related_list = entry["related_nodes"]
            if isinstance(rule_ids, list) and rule_id not in rule_ids:
                rule_ids.append(rule_id)
            if isinstance(rule_statuses, list):
                rule_statuses.append(status)
            if isinstance(source_ids, set):
                for node_id in source_node_ids:
                    if isinstance(node_id, str):
                        source_ids.add(node_id)
            if isinstance(related_list, list):
                for related_node in related_nodes:
                    if isinstance(related_node, dict):
                        related_list.append(related_node)

    catalogs: list[dict[str, object]] = []
    for article_id in sorted(grouped.keys()):
        entry = grouped[article_id]
        candidates = build_candidate_provisions(
            article_entry=entry,
            nodes_index=nodes_index,
        )
        entry["candidate_provisions"] = [
            candidate.model_dump() for candidate in candidates
        ]
        source_node_ids = entry.get("source_node_ids")
        if isinstance(source_node_ids, set):
            entry["source_node_ids"] = sorted(source_node_ids)
        catalogs.append(entry)

    LOGGER.info("Đã xây %s article catalog từ rules set.", len(catalogs))
    return catalogs


def build_candidate_provisions(
    article_entry: dict[str, object],
    nodes_index: dict[str, dict[str, object]],
) -> list[CandidateProvision]:
    """Tạo danh sách candidate provisions cho một Article.

    Args:
        article_entry: Dữ liệu article catalog thô.
        nodes_index: Index node_id -> node từ nodes.json.

    Returns:
        list[CandidateProvision]: Danh sách candidate provisions.

    Raises:
        CustomException: Khi không tạo được candidate hợp lệ.
    """
    article_id = str(article_entry.get("article_id", ""))
    document_id = str(article_entry.get("document_id", ""))
    document_name = str(
        article_entry.get("document_name", get_document_name(document_id))
    )
    related_nodes = article_entry.get("related_nodes", [])
    if not isinstance(related_nodes, list):
        related_nodes = []

    node_map: dict[str, dict[str, object]] = {}

    article_node = nodes_index.get(article_id)
    if isinstance(article_node, dict):
        node_map[article_id] = _build_related_node_from_node(
            node=article_node,
            citation=_build_default_citation(node_id=article_id, node=article_node),
        )

    source_node_ids = article_entry.get("source_node_ids", [])
    if isinstance(source_node_ids, (list, set, tuple)):
        for node_id in source_node_ids:
            if not isinstance(node_id, str) or node_id in node_map:
                continue
            node = nodes_index.get(node_id)
            if not isinstance(node, dict):
                continue
            if extract_article_id(node_id=node_id) != article_id:
                continue
            node_map[node_id] = _build_related_node_from_node(
                node=node,
                citation=_build_default_citation(node_id=node_id, node=node),
            )

    for related_node in related_nodes:
        node_id = related_node.get("node_id")
        node = related_node.get("node")
        if not isinstance(node_id, str) or not isinstance(node, dict):
            continue
        if extract_article_id(node_id=node_id) != article_id:
            continue
        node_map[node_id] = related_node

    candidates: list[CandidateProvision] = []
    for node_id in sorted(node_map.keys(), key=_candidate_sort_key):
        related_node = node_map[node_id]
        node = related_node.get("node")
        if not isinstance(node, dict):
            continue
        level = infer_node_level(node=node)
        content = extract_node_content(node=node, level=level)
        if not content:
            LOGGER.warning("Bỏ qua node không có content: %s", node_id)
            continue
        citation = str(
            related_node.get("citation")
            or _build_default_citation(node_id=node_id, node=node)
        )
        hierarchy = build_hierarchy_for_node(
            node=node,
            article_id=article_id,
            nodes_index=nodes_index,
        )
        context = _build_parent_context(node=node, level=level, nodes_index=nodes_index)
        candidate = CandidateProvision(
            candidate_id=len(candidates) + 1,
            document_id=document_id,
            document_name=document_name,
            node_id=node_id,
            citation=citation,
            level=level,
            hierarchy=hierarchy,
            content=content,
            context=context,
        )
        candidates.append(candidate)

    if not candidates:
        raise CustomException(
            message=f"Article {article_id} không có candidate provision hợp lệ.",
            status_code=400,
            error_code="EMPTY_ARTICLE_CANDIDATES",
        )
    return candidates


def _collect_article_ids(
    source_node_ids: list[object],
    related_nodes: list[object],
) -> list[str]:
    """Thu thập danh sách Article ID từ source và related nodes.

    Args:
        source_node_ids: Danh sách source node IDs.
        related_nodes: Danh sách related nodes.

    Returns:
        list[str]: Danh sách Article ID duy nhất.
    """
    article_ids: set[str] = set()
    for node_id in source_node_ids:
        if isinstance(node_id, str) and node_id:
            article_ids.add(extract_article_id(node_id=node_id))
    for related_node in related_nodes:
        if not isinstance(related_node, dict):
            continue
        node_id = related_node.get("node_id")
        if isinstance(node_id, str) and node_id:
            article_ids.add(extract_article_id(node_id=node_id))
    return sorted(article_ids)


def _build_related_node_from_node(
    node: dict[str, object], citation: str
) -> dict[str, object]:
    """Tạo cấu trúc related node từ node thô.

    Args:
        node: Node dữ liệu.
        citation: Citation hiển thị.

    Returns:
        dict[str, object]: Related node chuẩn hóa.
    """
    return {
        "node_id": node.get("node_id"),
        "citation": citation,
        "node": node,
    }


def infer_node_level(node: dict[str, object]) -> Literal["article", "clause", "point"]:
    """Suy ra cấp độ provision từ label/type.

    Args:
        node: Node dữ liệu.

    Returns:
        Literal["article", "clause", "point"]: Cấp độ provision.

    Raises:
        CustomException: Khi không xác định được cấp độ hợp lệ.
    """
    labels = node.get("labels")
    label_set = {str(label) for label in labels} if isinstance(labels, list) else set()
    for key in ("label", "type"):
        value = node.get(key)
        if isinstance(value, str) and value:
            label_set.add(value)

    if "Point" in label_set:
        return "point"
    if "Clause" in label_set:
        return "clause"
    if "Article" in label_set:
        return "article"
    raise CustomException(
        message=f"Node {node.get('node_id')} không có label Article/Clause/Point.",
        status_code=400,
        error_code="INVALID_NODE_LEVEL",
    )


def extract_node_content(node: dict[str, object], level: str) -> str:
    """Lấy nội dung pháp lý từ node theo cấp độ.

    Args:
        node: Node dữ liệu.
        level: Cấp độ node.

    Returns:
        str: Nội dung pháp lý.
    """
    if level == "article":
        value = node.get("full_text") or node.get("text") or ""
    else:
        value = node.get("text") or node.get("full_text") or ""
    return str(value).strip()


def _build_default_citation(node_id: str, node: dict[str, object]) -> str:
    """Tạo citation mặc định khi rules set không có citation.

    Args:
        node_id: Node ID.
        node: Node dữ liệu.

    Returns:
        str: Citation mặc định.
    """
    document_id = str(node.get("document_id") or node_id.split("_D", 1)[0])
    document_name = get_document_name(document_id=document_id)
    article_match = re.search(r"_D(\d+)", node_id)
    clause_match = re.search(r"_K(\d+)", node_id)
    point_match = re.search(r"_DIEM_([A-ZĐ])", node_id)
    parts: list[str] = []
    if point_match:
        parts.append(f"điểm {point_match.group(1).lower()}")
    if clause_match:
        parts.append(f"khoản {clause_match.group(1)}")
    if article_match:
        parts.append(f"Điều {article_match.group(1)}")
    if not parts:
        return node_id
    return " ".join(parts) + f" {document_name}"


HIERARCHY_LABELS: dict[str, str] = {
    "Article": "article",
    "Clause": "clause",
    "Point": "point",
    "Section": "section",
    "SubSection": "subsection",
    "Part": "part",
    "Chapter": "chapter",
}


def build_hierarchy_for_node(
    node: dict[str, object],
    article_id: str,
    nodes_index: dict[str, dict[str, object]],
) -> LegalHierarchy:
    """Dựng hierarchy bằng cách đi ngược chuỗi parent_id.

    Args:
        node: Node dữ liệu.
        article_id: Article ID.
        nodes_index: Index node_id -> node.

    Returns:
        LegalHierarchy: Hierarchy chuẩn hóa từ metadata nguồn.
    """
    values: dict[str, Optional[str]] = {
        "article": None,
        "clause": None,
        "point": None,
        "section": None,
        "subsection": None,
        "part": None,
        "chapter": None,
    }
    current: Optional[dict[str, object]] = node
    visited: set[str] = set()
    while isinstance(current, dict):
        current_id = current.get("node_id")
        if not isinstance(current_id, str) or current_id in visited:
            break
        visited.add(current_id)
        node_labels = _extract_labels(node=current)
        for label, key in HIERARCHY_LABELS.items():
            if label in node_labels and values[key] is None:
                values[key] = _normalize_scalar(current.get("number"))
        parent_id = current.get("parent_id")
        current = nodes_index.get(parent_id) if isinstance(parent_id, str) else None

    if values["article"] is None:
        values["article"] = _extract_article_number(article_id=article_id)
    node_id = str(node.get("node_id", ""))
    if values["clause"] is None and values["point"] is not None:
        values["clause"] = _extract_clause_number(node_id=node_id)
    if values["point"] is None and values["clause"] is not None:
        values["point"] = _extract_point_value(node_id=node_id)
    return LegalHierarchy(**values)


def _build_parent_context(
    node: dict[str, object],
    level: str,
    nodes_index: dict[str, dict[str, object]],
) -> Optional[str]:
    """Lấy text Khoản cha làm ngữ cảnh cho candidate là Điểm.

    Args:
        node: Node dữ liệu.
        level: Cấp độ node.
        nodes_index: Index node_id -> node.

    Returns:
        Optional[str]: Text Khoản cha hoặc None.
    """
    if level != "point":
        return None
    parent_id = node.get("parent_id")
    if not isinstance(parent_id, str):
        return None
    parent = nodes_index.get(parent_id)
    if not isinstance(parent, dict):
        return None
    return extract_node_content(node=parent, level="clause") or None


def _extract_labels(node: dict[str, object]) -> set[str]:
    """Trích tập label/type từ node.

    Args:
        node: Node dữ liệu.

    Returns:
        set[str]: Tập label.
    """
    labels: set[str] = set()
    raw_labels = node.get("labels")
    if isinstance(raw_labels, list):
        labels.update(str(label) for label in raw_labels if label)
    for key in ("label", "type"):
        value = node.get(key)
        if isinstance(value, str) and value:
            labels.add(value)
    return labels


def _extract_article_number(article_id: str) -> Optional[str]:
    """Trích số Điều từ Article ID.

    Args:
        article_id: Article ID.

    Returns:
        Optional[str]: Số Điều.
    """
    match = re.search(r"_D(\d+)$", article_id)
    return match.group(1) if match else None


def _extract_clause_number(node_id: str) -> Optional[str]:
    """Trích số Khoản từ node ID.

    Args:
        node_id: Node ID.

    Returns:
        Optional[str]: Số Khoản.
    """
    match = re.search(r"_K(\d+)", node_id)
    return match.group(1) if match else None


def _extract_point_value(node_id: str) -> Optional[str]:
    """Trích giá trị Điểm từ node ID.

    Args:
        node_id: Node ID.

    Returns:
        Optional[str]: Giá trị điểm.
    """
    match = re.search(r"_DIEM_([A-ZĐ])", node_id)
    return match.group(1).lower() if match else None


def _candidate_sort_key(node_id: str) -> tuple[int, int, str]:
    """Tạo khóa sắp xếp candidate theo Article/Clause/Point.

    Args:
        node_id: Node ID.

    Returns:
        tuple[int, int, str]: Khóa sắp xếp.
    """
    clause_match = re.search(r"_K(\d+)", node_id)
    point_match = re.search(r"_DIEM_([A-ZĐ])", node_id)
    clause_num = int(clause_match.group(1)) if clause_match else -1
    point_num = ord(point_match.group(1)) if point_match else -1
    return (clause_num, point_num, node_id)


def _normalize_scalar(value: object) -> Optional[str]:
    """Chuẩn hóa giá trị scalar sang string.

    Args:
        value: Giá trị đầu vào.

    Returns:
        Optional[str]: Giá trị string hoặc None.
    """
    if value is None:
        return None
    if isinstance(value, (str, int, float)):
        text = str(value).strip()
        return text or None
    return None
