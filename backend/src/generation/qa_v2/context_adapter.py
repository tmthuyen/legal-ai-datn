"""Chuyển selected article context thành dữ liệu đầu vào cho sinh QA V2.

Module này đọc ``qa_selected_article_context.json``, flatten các node
Article/Clause/Point, gán ``candidate_id`` và dựng supporting context cho
ngoại lệ/tham chiếu.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from src.common.custom_exception import CustomException
from src.generation.models import CandidateProvision
from src.generation.seed_catalog import (
    build_hierarchy_for_node,
    extract_article_id,
    extract_node_content,
    get_document_category,
    infer_node_level,
)
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(
    name="qa_v2_context_adapter", filename="qa_v2_context_adapter.log"
)


@dataclass
class ArticleContextBundle:
    """Dữ liệu context đã chuẩn hóa cho một Article."""

    article_id: str
    category: str
    article_context: dict[str, object]
    candidates: list[CandidateProvision]
    supporting_context: list[dict[str, object]]
    related_rules: list[dict[str, object]] = field(default_factory=list)
    candidate_map: dict[int, CandidateProvision] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Tạo mapping candidate_id -> candidate sau khi khởi tạo."""
        self.candidate_map = {
            candidate.candidate_id: candidate for candidate in self.candidates
        }


class ContextAdapter:
    """Đọc và chuẩn hóa selected article context."""

    def __init__(self, context_path: Path) -> None:
        """Khởi tạo adapter và tải file context.

        Args:
            context_path: Đường dẫn file context đã chọn.

        Raises:
            CustomException: Khi file không tồn tại hoặc sai cấu trúc.
        """
        self.context_path = context_path
        self._articles = self._load_articles()

    def get_articles(self) -> list[dict[str, object]]:
        """Trả về danh sách Article gốc trong context.

        Returns:
            list[dict[str, object]]: Danh sách Article.
        """
        return self._articles

    def get_article_ids(self) -> list[str]:
        """Trả về danh sách article_id theo thứ tự context.

        Returns:
            list[str]: Danh sách article_id.
        """
        return [
            str(article.get("article_id", ""))
            for article in self._articles
            if article.get("article_id")
        ]

    def get_article(self, article_id: str) -> dict[str, object]:
        """Lấy Article gốc theo article_id.

        Args:
            article_id: Mã Article cần lấy.

        Returns:
            dict[str, object]: Article gốc.

        Raises:
            CustomException: Khi không tìm thấy Article.
        """
        for article in self._articles:
            if str(article.get("article_id", "")) == article_id:
                return article
        raise CustomException(
            message=f"Không tìm thấy article_id trong context: {article_id}",
            status_code=404,
            error_code="ARTICLE_NOT_FOUND",
        )

    def build_bundle(self, article: dict[str, object]) -> ArticleContextBundle:
        """Chuẩn hóa một Article thành bundle dùng cho prompt và validate.

        Args:
            article: Article gốc trong context.

        Returns:
            ArticleContextBundle: Bundle đã chuẩn hóa.

        Raises:
            CustomException: Khi Article thiếu dữ liệu bắt buộc.
        """
        article_id = str(article.get("article_id", "")).strip()
        if not article_id:
            raise CustomException(
                message="Article thiếu article_id.",
                status_code=400,
                error_code="MISSING_ARTICLE_ID",
            )

        primary = article.get("primary")
        primary_nodes = (
            primary.get("nodes", [])
            if isinstance(primary, dict) and isinstance(primary.get("nodes"), list)
            else []
        )
        exception_groups = self._as_list(article.get("exception_context"))
        reference_groups = self._as_list(article.get("reference_context"))

        node_groups: list[list[dict[str, object]]] = [self._as_node_list(primary_nodes)]
        for group in exception_groups + reference_groups:
            if isinstance(group, dict):
                node_groups.append(self._as_node_list(group.get("nodes", [])))

        all_nodes: list[dict[str, object]] = []
        for group_nodes in node_groups:
            all_nodes.extend(group_nodes)
        nodes_index = {
            str(node.get("node_id")): node
            for node in all_nodes
            if isinstance(node.get("node_id"), str)
        }

        candidates: list[CandidateProvision] = []
        seen_node_ids: set[str] = set()
        node_id_to_candidate_id: dict[str, int] = {}
        for group_nodes in node_groups:
            for node in group_nodes:
                node_id = node.get("node_id")
                if (
                    not isinstance(node_id, str)
                    or not node_id
                    or node_id in seen_node_ids
                ):
                    continue
                node_type = str(node.get("type", ""))
                if node_type not in {"Article", "Clause", "Point"}:
                    continue
                seen_node_ids.add(node_id)
                level = infer_node_level(node=node)
                citation = str(node.get("citation", "")).strip()
                if not citation:
                    raise CustomException(
                        message=f"Node thiếu citation: {node_id}",
                        status_code=400,
                        error_code="MISSING_NODE_CITATION",
                    )
                content = self._extract_content(node=node, level=level)
                hierarchy = build_hierarchy_for_node(
                    node=node,
                    article_id=extract_article_id(node_id=node_id),
                    nodes_index=nodes_index,
                )
                document_id = str(
                    node.get("document_id")
                    or article.get("document_id")
                    or node_id.split("_D", 1)[0]
                )
                document_name = self._extract_document_name(
                    citation=citation,
                    fallback=str(article.get("document_name", document_id)),
                )
                candidate_id = len(candidates) + 1
                context_text = self._build_parent_context(
                    node=node,
                    level=level,
                    nodes_index=nodes_index,
                )
                candidates.append(
                    CandidateProvision(
                        candidate_id=candidate_id,
                        document_id=document_id,
                        document_name=document_name,
                        node_id=node_id,
                        citation=citation,
                        level=level,
                        hierarchy=hierarchy,
                        content=content,
                        context=context_text,
                    )
                )
                node_id_to_candidate_id[node_id] = candidate_id

        supporting_context = self._build_supporting_context(
            exception_groups=exception_groups,
            reference_groups=reference_groups,
            node_id_to_candidate_id=node_id_to_candidate_id,
        )
        article_candidate = next(
            (candidate for candidate in candidates if candidate.level == "article"),
            None,
        )
        if article_candidate is None:
            raise CustomException(
                message=f"Article {article_id} thiếu candidate cấp Điều.",
                status_code=400,
                error_code="MISSING_ARTICLE_CANDIDATE",
            )

        document_id = str(article.get("document_id") or article_candidate.document_id)
        article_context: dict[str, object] = {
            "article_id": article_id,
            "node_id": article_candidate.node_id,
            "citation": article_candidate.citation,
            "content": article_candidate.content,
            "hierarchy": article_candidate.hierarchy.model_dump(),
            "topic": article.get("topic"),
            "description": article.get("description"),
        }
        related_rules = self._as_dict_list(article.get("related_rules"))
        return ArticleContextBundle(
            article_id=article_id,
            category=get_document_category(document_id=document_id),
            article_context=article_context,
            candidates=candidates,
            supporting_context=supporting_context,
            related_rules=related_rules,
        )

    def build_bundles(self) -> dict[str, ArticleContextBundle]:
        """Chuẩn hóa toàn bộ Article trong context.

        Returns:
            dict[str, ArticleContextBundle]: Mapping article_id -> bundle.
        """
        bundles: dict[str, ArticleContextBundle] = {}
        for article in self._articles:
            article_id = str(article.get("article_id", "")).strip()
            if not article_id:
                continue
            bundles[article_id] = self.build_bundle(article=article)
        LOGGER.info("Đã chuẩn hóa %s Article từ context.", len(bundles))
        return bundles

    def _load_articles(self) -> list[dict[str, object]]:
        """Đọc file context và kiểm tra danh sách articles.

        Returns:
            list[dict[str, object]]: Danh sách Article gốc.

        Raises:
            CustomException: Khi file không tồn tại hoặc cấu trúc không hợp lệ.
        """
        if not self.context_path.exists():
            raise CustomException(
                message=f"Không tìm thấy context file: {self.context_path}",
                status_code=404,
                error_code="CONTEXT_FILE_NOT_FOUND",
            )
        data = FileUtil.load_json_file(file_path=self.context_path)
        if not isinstance(data, dict):
            raise CustomException(
                message="Context file phải là JSON object.",
                status_code=400,
                error_code="INVALID_CONTEXT_FILE",
            )
        raw_articles = data.get("articles")
        if not isinstance(raw_articles, list):
            raise CustomException(
                message="Context file thiếu trường `articles` dạng list.",
                status_code=400,
                error_code="INVALID_CONTEXT_FILE",
            )
        return [article for article in raw_articles if isinstance(article, dict)]

    def _build_supporting_context(
        self,
        exception_groups: list[object],
        reference_groups: list[object],
        node_id_to_candidate_id: dict[str, int],
    ) -> list[dict[str, object]]:
        """Tóm tắt ngoại lệ và nội dung được dẫn chiếu cho prompt.

        Args:
            exception_groups: Danh sách nhóm exception_context.
            reference_groups: Danh sách nhóm reference_context.
            node_id_to_candidate_id: Mapping node_id -> candidate_id.

        Returns:
            list[dict[str, object]]: Danh sách supporting context gọn.
        """
        entries: list[dict[str, object]] = []
        for group in exception_groups + reference_groups:
            if not isinstance(group, dict):
                continue
            nodes_summary: list[dict[str, object]] = []
            raw_nodes = group.get("nodes", [])
            if isinstance(raw_nodes, list):
                for node in self._as_node_list(raw_nodes):
                    node_id = str(node.get("node_id", ""))
                    node_type = str(node.get("type", ""))
                    level = self._safe_level(node_type=node_type)
                    content = self._extract_content(node=node, level=level)
                    nodes_summary.append(
                        {
                            "candidate_id": node_id_to_candidate_id.get(node_id),
                            "node_id": node_id,
                            "citation": node.get("citation"),
                            "level": level,
                            "content": content,
                        }
                    )
            entries.append(
                {
                    "role": group.get("role"),
                    "relation": group.get("relation"),
                    "note": group.get("note"),
                    "linked_from_node_id": group.get("linked_from_node_id"),
                    "root_node_id": group.get("root_node_id"),
                    "rule_id": group.get("rule_id"),
                    "target_rule_id": group.get("target_rule_id"),
                    "nodes": nodes_summary,
                }
            )
        return entries

    def _build_parent_context(
        self,
        node: dict[str, object],
        level: str,
        nodes_index: dict[str, dict[str, object]],
    ) -> Optional[str]:
        """Lấy nội dung node cha cho candidate cấp Điểm.

        Args:
            node: Node hiện tại.
            level: Cấp của node.
            nodes_index: Index node_id -> node.

        Returns:
            Optional[str]: Nội dung node cha hoặc None.
        """
        if level != "point":
            return None
        parent_id = node.get("parent_id")
        if not isinstance(parent_id, str):
            return None
        parent = nodes_index.get(parent_id)
        if not isinstance(parent, dict):
            return None
        parent_content = self._extract_content(node=parent, level="clause")
        return parent_content or None

    def _extract_content(self, node: dict[str, object], level: str) -> str:
        """Lấy nội dung quy phạm của node.

        Args:
            node: Node dữ liệu.
            level: Cấp node.

        Returns:
            str: Nội dung đã chuẩn hóa.
        """
        content = node.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        return extract_node_content(node=node, level=level)

    def _extract_document_name(self, citation: str, fallback: str) -> str:
        """Trích tên văn bản từ citation đầy đủ.

        Args:
            citation: Citation của node.
            fallback: Tên văn bản dự phòng.

        Returns:
            str: Tên văn bản.
        """
        marker = "Điều "
        index = citation.find(marker)
        if index >= 0:
            after_article = citation[index + len(marker) :].strip()
            parts = after_article.split(maxsplit=1)
            if len(parts) == 2 and parts[1].strip():
                return parts[1].strip()
        return fallback

    def _safe_level(self, node_type: str) -> str:
        """Ánh xạ type node sang cấp provision.

        Args:
            node_type: Giá trị type của node.

        Returns:
            str: Cấp provision.
        """
        mapping = {
            "Article": "article",
            "Clause": "clause",
            "Point": "point",
        }
        return mapping.get(node_type, "article")

    def _as_list(self, value: object) -> list[object]:
        """Chuẩn hóa giá trị có thể là list.

        Args:
            value: Giá trị gốc.

        Returns:
            list[object]: Danh sách kết quả.
        """
        return value if isinstance(value, list) else []

    def _as_node_list(self, value: object) -> list[dict[str, object]]:
        """Lọc danh sách node là dict.

        Args:
            value: Giá trị gốc.

        Returns:
            list[dict[str, object]]: Danh sách node hợp lệ.
        """
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, dict)]

    def _as_dict_list(self, value: object) -> list[dict[str, object]]:
        """Lọc danh sách phần tử là dict.

        Args:
            value: Giá trị gốc.

        Returns:
            list[dict[str, object]]: Danh sách dict hợp lệ.
        """
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, dict)]
