import json
from typing import Any, Optional

from src.common.constants import LegalHierarchyLabels, MinimumScoreThresholds
from src.common.custom_exception import CustomException
from src.common.schemas import LegalHierarchy
from src.graph.graph_service import LegalGraphService
from src.retrieval.graph_traverse import GraphTraverse
from src.retrieval.hybrid import HybridSearcher
from src.retrieval.legal_query_extractor import LegalQueryExtractor
from src.retrieval.reranker import CrossEncoderReranker
from src.retrieval.retrieval_util import RetrievalUtil
from src.retrieval.semantic import SemanticSearcher
from src.utils.logger import setup_logger
from src.utils.time_util import TimeUtil

logger = setup_logger("retrieval_service", filename="retrieval_service.log")


class RetrievalService:
    """Điều phối hai luồng Retrieval: theo phân cấp và Hybrid + Graph."""

    def __init__(
        self,
        legal_query_extractor: LegalQueryExtractor,
        legal_graph_service: LegalGraphService,
        semantic_service: SemanticSearcher,
        hybrid_service: HybridSearcher,
        graph_traverse: GraphTraverse,
    ):
        """Khởi tạo orchestrator.

        Args:
            legal_graph_service: Service truy vấn đồ thị.
            legal_query_extractor: Bộ parse câu hỏi -> phân cấp.
            semantic_service: Service tìm kiếm ngữ nghĩa.
            hybrid_service: Service tìm kiếm kết hợp Hybrid (Semantic + BM25).
            graph_traverse: Bộ duyệt đồ thị; mặc định tự khởi tạo từ graph service.
        """
        # Check parameter
        if not legal_query_extractor:
            logger.warning("Thiếu legal_query_extractor khi khởi tạo RetrievalService")
        if (
            not legal_graph_service
            or not semantic_service
            or not hybrid_service
            or not graph_traverse
        ):
            raise CustomException(
                message="Thiếu tham số khởi tạo RetrievalService",
                status_code=500,
                error_code="INTERNAL_SERVER_ERROR",
            )

        self._semantic_service = semantic_service
        self._legal_graph_service = legal_graph_service
        self._extractor = legal_query_extractor
        self._hybrid_service = hybrid_service
        self._graph_traverse = graph_traverse
        self._post_flat_rerankers: dict[
            tuple[str, str, str, str], CrossEncoderReranker
        ] = {}

        logger.info("Khởi tạo RetrievalService thành công.")

    def _resolve_reranker(
        self, config_data: Optional[Any] = None
    ) -> Optional[CrossEncoderReranker]:
        """Lấy hoặc nạp động CrossEncoderReranker theo cấu hình `ConfigData`."""
        existing = (
            getattr(self._hybrid_service, "reranker", None)
            if self._hybrid_service is not None
            else None
        )
        if config_data is None:
            return existing
        if not getattr(config_data, "reranker_enabled", True):
            return None

        target_model = getattr(config_data, "reranker_model_name", None)
        target_device = getattr(config_data, "reranker_device", None)
        target_backend = getattr(config_data, "reranker_backend", None)
        target_space = getattr(config_data, "reranker_api_space", None)
        target_api_name = getattr(config_data, "reranker_api_name", None)

        if existing is not None:
            same_model = not target_model or existing.model_name == target_model
            same_device = (
                target_backend == "gradio_api"
                or not target_device
                or existing.device == target_device
            )
            same_backend = not target_backend or existing.backend == target_backend
            same_space = target_backend != "gradio_api" or (
                (not target_space or existing.api_space == target_space)
                and (not target_api_name or existing.api_name == target_api_name)
            )
            if same_model and same_device and same_backend and same_space:
                return existing

        cache_key = (
            str(target_backend or "local"),
            str(target_space or ""),
            str(target_model or ""),
            str(target_device or "auto"),
        )
        if cache_key in self._post_flat_rerankers:
            return self._post_flat_rerankers[cache_key]

        reranker = CrossEncoderReranker(
            model_name=target_model,
            device=target_device,
            batch_size=getattr(config_data, "reranker_batch_size", None),
            max_length=getattr(config_data, "reranker_max_length", None),
            query_char_limit=getattr(config_data, "reranker_query_char_limit", None),
            passage_char_limit=getattr(
                config_data, "reranker_passage_char_limit", None
            ),
            fusion_mode=getattr(config_data, "reranker_fusion_mode", "minmax"),
            fusion_alpha=getattr(config_data, "reranker_fusion_alpha", 0.4),
            backend=target_backend,
            api_space=target_space,
            api_name=target_api_name,
        )
        try:
            reranker.load_model()
        except Exception as exc:
            if reranker.backend == "gradio_api":
                logger.warning(
                    "Chưa kết nối được Gradio Reranker Space (%s); giữ fallback an toàn.",
                    exc,
                )
            else:
                raise
        self._post_flat_rerankers[cache_key] = reranker
        return reranker

    def rerank_post_flat(
        self,
        query_text: str,
        relevant_laws: list[dict],
        config_data: Optional[Any] = None,
        strategy: str = "smart",
        top_k: Optional[int] = None,
        short_article_char_limit: int = 1800,
        include_legal_relations: bool = True,
        max_total_chars: Optional[int] = None,
    ) -> list[dict]:
        """Chuẩn hóa ứng viên sau bước Graph+Flat rồi chấm lại bằng CrossEncoderReranker.

        Args:
            query_text: Câu hỏi người dùng.
            relevant_laws: Danh sách Điều luật từ `build_relevant_laws` (đã có `descendants`).
            config_data: Cấu hình động (`ConfigData`).
            strategy: `'smart'` (gom từ `descendants`) hoặc `'raw'` (`flattened_with_descendants`).
            top_k: Số lượng mảnh tối đa giữ lại sau rerank.
            short_article_char_limit: Ngưỡng giữ nguyên cả Điều khi `strategy='smart'`.
            include_legal_relations: Có đưa các node tham chiếu ngoài `CONTAINS` vào rerank không.
            max_total_chars: Ngân sách ký tự tối đa (tuỳ chọn) cho danh sách đầu ra.
        """
        candidates = RetrievalUtil.prepare_post_flat_candidates(
            relevant_laws=relevant_laws,
            mode=strategy,
            short_article_char_limit=short_article_char_limit,
            include_legal_relations=include_legal_relations,
        )
        reranker = self._resolve_reranker(config_data=config_data)
        fusion_mode = (
            getattr(config_data, "reranker_fusion_mode", None)
            if config_data is not None
            else None
        )
        fusion_alpha = (
            getattr(config_data, "reranker_fusion_alpha", None)
            if config_data is not None
            else None
        )
        batch_size = (
            getattr(config_data, "reranker_batch_size", None)
            if config_data is not None
            else None
        )
        max_length = (
            getattr(config_data, "reranker_max_length", None)
            if config_data is not None
            else None
        )
        return RetrievalUtil.rerank_post_flat_candidates(
            query_text=query_text,
            candidates=candidates,
            reranker=reranker,
            top_k=top_k,
            max_total_chars=max_total_chars,
            fusion_mode=fusion_mode,
            fusion_alpha=fusion_alpha,
            batch_size=batch_size,
            max_length=max_length,
        )

    def format_node(self, node: dict[str, Any]) -> dict[str, Any]:
        """Giữ nguyên toàn bộ field gốc của node và bổ sung `citation` tuyệt đối.

        Args:
            node: Dict node đọc từ graph.

        Returns:
            Dict gồm toàn bộ field gốc của node + `citation`.
        """
        node_id = node.get("node_id")
        return {
            **node,
            "citation": self._legal_graph_service.get_citation_path(node_id),
        }

    def retrieve(
        self,
        query_text: str,
    ) -> dict[str, Any]:
        """Chạy pipeline Retrieval V1 cho một câu hỏi.

        Args:
            query_text: Câu hỏi người dùng (có trích dẫn vị trí luật).

        Returns:
            {
                "input": query_text,
                "extracted_hierarchy": dict,  # phân cấp parse được từ câu hỏi
                "node_information": dict,  # thông tin node parse được từ câu hỏi
                "related_documents": list[dict],  # danh sách document liên quan
                "related_nodes": list[dict],  # danh sách node liên quan
                "relationships": list[dict],  # danh sách quan hệ giữa các node liên quan
            }
        """

        logger.info(f"Nhận câu hỏi: {query_text}")

        # Khử trùng theo id (dict giữ thứ tự chèn, tránh lỗi set không chứa được dict).
        related_documents: dict[str, dict[str, Any]] = {}
        related_nodes: dict[str, dict[str, Any]] = {}
        related_relationships: list[tuple[str, dict[str, Any]]] = []

        # # văn bản hard code để test (vì chưa có model trích xuất document_name từ câu hỏi)
        # default_document = "Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013"

        # # (1) Parse cấu trúc từ câu hỏi.
        # extracted = self._extractor.extract_hierarchy(
        #     query_text=query_text, document=default_document
        # )

        # Dùng khi có model tự trích xuất
        extracted = self._extractor.extract_hierarchy_with_model(query_text=query_text)

        has_hierarchy = extracted.get("has_hierarchy", False)
        valid_hierarchy = extracted.get("valid_hierarchy", False)
        hierarchy_dict = extracted.get("hierarchy", {})
        hierarchy = LegalHierarchy.from_dict(hierarchy_dict)

        logger.info("Kiểm tra hợp lệ phân cấp: " + str(valid_hierarchy))
        logger.info(
            f"Phân cấp parse được từ câu hỏi: {json.dumps(hierarchy_dict, ensure_ascii=False)}"
        )

        EMPTY_RESULT = {
            "input": query_text,
            "extracted_hierarchy": hierarchy_dict,
            "node_information": None,
            "related_documents": [],
            "related_nodes": [],
            "relationships": [],
        }

        is_document_type = False
        if has_hierarchy:
            try:
                node_type = hierarchy.get_node_type()
                is_document_type = node_type == LegalHierarchyLabels.Document
            except CustomException:
                has_hierarchy = False

            if has_hierarchy and hierarchy.document:
                # Lọc semantic kiểm trả document có chính xác hay tồn tại trong graph, nếu score thấp sẽ bỏ qua
                semantic_search_documents = (
                    self._semantic_service.semantic_search_by_text_and_label(
                        text=hierarchy.document,
                        label=LegalHierarchyLabels.Document,
                        top_k=1,
                    )
                )

                if (
                    not semantic_search_documents
                    or semantic_search_documents[0].get("score", 0)
                    < MinimumScoreThresholds.SEMANTIC_SEARCH_DOCUMENTS
                ):
                    logger.warning(
                        f"Không tìm thấy document chính xác từ semantic search cho document: {hierarchy.document}"
                    )
                    hierarchy.document = None
                    has_hierarchy = False

        # Nếu có cấu trúc phân cấp thì search theo phân cấp,
        if has_hierarchy and not is_document_type:
            logger.info(f"Tìm kiếm thông tin node theo phân cấp đã trích xuất")
            # Phân cấp không hợp lệ thì return và lỗi
            if not valid_hierarchy:
                raise CustomException(
                    f"Phân cấp parse được từ câu hỏi không hợp lệ: {json.dumps(hierarchy_dict, ensure_ascii=False)}",
                    status_code=400,
                )

            # Tìm kiếm theo document name với semantic để lấy top document liên quan
            logger.info(
                f"Tìm kiếm ngữ nghĩa (semantic search) theo document name: {hierarchy.document}"
            )
            semantic_search_documents = (
                self._semantic_service.semantic_search_by_text_and_label(
                    text=hierarchy.document,
                    label=LegalHierarchyLabels.Document,
                    top_k=5,
                )
            )
            logger.info(
                f"Kết quả tìm kiếm ngữ nghĩa: {len(semantic_search_documents)} results."
            )

            # Duyệt các doc vừa tìm để tạo node
            for doc in semantic_search_documents:
                label = doc.get("label")
                # Nếu khong phải document thì bỏ qua
                if label != LegalHierarchyLabels.Document:
                    logger.warning(
                        f"Document {doc.get('title')} (document_id: {doc.get('document_id')}) bị loại bỏ do label không phải Document ({label})."
                    )
                    continue

                document_id = doc.get("document_id") or doc.get("node_id")
                document_name = doc.get("title")
                score = doc.get("score", 0)

                logger.info(
                    f"Kiểm tra document: {document_name} (document_id: {document_id}) (score: {score})"
                )

                if document_id is None:
                    continue

                # Lọc document theo score threshold
                if score < MinimumScoreThresholds.SEMANTIC_SEARCH_DOCUMENTS:
                    logger.warning(
                        f"Document {document_name} (document_id: {document_id}) bị loại bỏ do score thấp ({score} < {MinimumScoreThresholds.SEMANTIC_SEARCH_DOCUMENTS})."
                    )
                    continue

                # Thử nghiệm tạo node_id từ document_id, nếu không có thì bỏ qua
                node_id = hierarchy.get_node_id_from_document_id(
                    document_id=document_id
                )
                if node_id is None:
                    logger.warning(
                        f"Không thể tạo node_id từ document_id: {document_id}"
                    )
                    continue

                # tìm kiếm node trên graph
                # Không có thì loại bỏ,
                node = self._legal_graph_service.get_node_by_id(node_id)
                if node is None:
                    logger.warning(f"Không tìm thấy node với node_id {node_id}")
                    continue

                logger.info(f"Tìm thấy node với node_id {node_id}")

                related_nodes[node_id] = node

                logger.info(
                    "Gom các node liên quan (cha, con, con cháu) và quan hệ pháp lý"
                )
                for related_node in self._graph_traverse.traverse_node_hierarchy(
                    node_id
                ):
                    related_nodes[related_node["node_id"]] = related_node

                legal_relationships = [
                    (node_id, relation)
                    for relation in self._graph_traverse.traverse_legal_relations(
                        node_id
                    )
                ]
                related_relationships.extend(legal_relationships)

                logger.info(f"Quan hệ pháp lý liên quan: {legal_relationships}.")

                related_documents[document_id] = doc

            # Nếu không có node và document nào được tìm thấy, return
            if (not related_nodes or len(related_nodes) == 0) and (
                not related_documents or len(related_documents) == 0
            ):
                logger.warning(
                    "Không tìm thấy node hoặc document nào liên quan từ phân cấp parse được."
                )
                return EMPTY_RESULT

            # =======================================================
            # lọc lại các node liên quan nhất với query_text bằng semantic search, giảm số lượng node cần xử lý bước sau
            # RERANKING: kiểm trả các node liên quan có khớp nội dung không
            # trả về các node liên quan, các document chứa node liên quan, các quan hệ pháp lý
            # =======================================================

            # Chọn lọc Document chính xác nhất là document  của node, không loại doc liên quan
            # Kiểm tra chính tả vì có thể sai tên document và semantic không chính xác hoàn toàn
            logger.info(
                f"Lọc document chính xác nhất của node, không loại doc liên quan"
            )
            top_score = 0
            for doc in semantic_search_documents:
                score = doc.get("score", 0)
                if score > top_score:
                    top_score = score
                    hierarchy.document = doc.get("title")
                    hierarchy_dict = hierarchy.to_dict()
            logger.info(
                f"Document chính xác nhất của node: {hierarchy.document} (score: {top_score})"
            )

            logger.info(
                f"Tổng hợp kết quả: {len(related_nodes)} nodes, {len(related_documents)} documents, {len(related_relationships)} relationships."
            )

            return {
                "input": query_text,
                "extracted_hierarchy": hierarchy_dict,
                "node_information": hierarchy.get_all_info() if hierarchy else None,
                "related_documents": [
                    self.format_node(doc) for doc in related_documents.values()
                ],
                "related_nodes": [
                    self.format_node(node) for node in related_nodes.values()
                ],
                "relationships": self._graph_traverse.build_flat_relationships(
                    nodes=list(related_nodes.values()),
                    legal_relationships=related_relationships,
                ),
            }

        # Nếu không có phân cấp: hybrid search (V2) hoặc semantic search (V1) để tìm node liên quan.
        if not has_hierarchy or is_document_type:
            logger.info(
                f"Không tìm thấy phân cấp trong câu hỏi, sẽ tìm kiếm node liên quan bằng Hybrid/Semantic search."
            )

            # Ưu tiên Hybrid Search nếu được inject, ngược lại dùng Semantic Search
            searcher = (
                self._hybrid_service
                if self._hybrid_service is not None
                else self._semantic_service
            )
            search_nodes = searcher.search(
                query=query_text,
                top_k=10,
            )

            if not search_nodes or "results" not in search_nodes:
                logger.warning(
                    "Không tìm thấy node hoặc document nào liên quan từ search service."
                )
                return EMPTY_RESULT

            related_nodes_found = search_nodes.get("related_nodes", [])
            related_documents_found = search_nodes.get("related_documents", [])

            logger.info(
                f"Kết quả tìm kiếm liên quan: {len(related_nodes_found)} nodes, {len(related_documents_found)} documents."
            )

            if not related_nodes_found and not related_documents_found:
                logger.warning(
                    "Không tìm thấy node hoặc document nào liên quan từ search service."
                )
                return EMPTY_RESULT

            # Gom trước các document đã tìm thấy từ tầng search
            for doc in related_documents_found:
                did = doc.get("node_id") or doc.get("document_id")
                if did and did not in related_documents:
                    related_documents[did] = doc

            # Duyệt kết quả tìm kiếm làm Seed Nodes để mở rộng đồ thị
            for node in related_nodes_found:
                node_id = node.get("node_id")
                if not node_id:
                    logger.error(f"Node không có node_id, bỏ qua: {node}")
                    continue

                # check score threshold
                score = node.get("score", 0)
                is_hybrid = (
                    node.get("retrieval_source", "").startswith("hybrid")
                    or "rrf_score" in node
                )
                node_text = (
                    node.get("title")
                    or node.get("text")
                    or node.get("full_text")
                    or "Unknown"
                )

                if is_hybrid:
                    # Với Hybrid RRF, loại bỏ các kết quả có score <= 0
                    if score <= 0:
                        continue
                else:
                    # Với Semantic Cosine thuần, lọc theo ngưỡng tối thiểu
                    if score < MinimumScoreThresholds.SEMANTIC_SEARCH_NODES:
                        logger.warning(
                            f"Node {node_text} (node_id: {node_id}) bị loại bỏ do score thấp ({score} < {MinimumScoreThresholds.SEMANTIC_SEARCH_NODES})."
                        )
                        continue

                # thêm seed node vào tập kết quả
                related_nodes[node_id] = node

                # check label node thuộc cấp nào, duyệt các node con dựa trên cấp
                label = node.get("label")
                if label is None:
                    logger.warning(
                        f"Node {node_text} (node_id: {node_id}) không có label, bỏ qua."
                    )
                    continue

                high_level_labels = {
                    LegalHierarchyLabels.Document,
                    LegalHierarchyLabels.Part,
                    LegalHierarchyLabels.Chapter,
                }
                low_level_labels = {
                    LegalHierarchyLabels.Section,
                    LegalHierarchyLabels.SubSection,
                    LegalHierarchyLabels.Article,
                    LegalHierarchyLabels.Clause,
                    LegalHierarchyLabels.Point,
                }

                if label in high_level_labels:
                    logger.info(
                        f"Node {node_text} (node_id: {node_id}) là cấp cao ({label})"
                    )
                elif label in low_level_labels:
                    logger.info(
                        f"Node {node_text} (node_id: {node_id}) là cấp thấp ({label})"
                    )
                    nodes = self._graph_traverse.traverse_node_hierarchy(node_id)
                    for n in nodes:
                        nid = n.get("node_id")
                        if not nid:
                            continue
                        if nid in related_nodes:
                            # Bảo toàn metadata truy xuất (score, rank, retrieval_source...) của seed node
                            related_nodes[nid] = {**n, **related_nodes[nid]}
                        else:
                            related_nodes[nid] = n

                    legal_relationships = [
                        (node_id, relation)
                        for relation in self._graph_traverse.traverse_legal_relations(
                            node_id
                        )
                    ]
                    related_relationships.extend(legal_relationships)

                    logger.info(f"Quan hệ pháp lý liên quan: {legal_relationships}.")

            # Gom bổ sung các document tương ứng cho tất cả các node trong related_nodes
            for n in list(related_nodes.values()):
                doc_id = n.get("document_id")
                if doc_id and doc_id not in related_documents:
                    doc = self._legal_graph_service.get_document(doc_id)
                    if doc:
                        related_documents[doc_id] = doc

            # Format output chuẩn 6-key
            return {
                "input": query_text,
                "extracted_hierarchy": None,
                "node_information": None,
                "related_documents": [
                    self.format_node(doc) for doc in related_documents.values()
                ],
                "related_nodes": [
                    self.format_node(node) for node in related_nodes.values()
                ],
                "relationships": self._graph_traverse.build_flat_relationships(
                    nodes=list(related_nodes.values()),
                    legal_relationships=related_relationships,
                ),
            }

    def _execute_hybrid_and_graph(
        self,
        query_text: str,
        top_k: int,
        config_data: Optional[Any],
        rerank_in_stage1: bool,
        log_label: str,
    ) -> dict[str, Any]:
        """Thực thi phần chung Hybrid/Semantic Search + mở rộng Graph + flat descendants."""
        logger.info(f"Nhận câu hỏi ({log_label}): {query_text}")

        searcher = (
            self._hybrid_service
            if self._hybrid_service is not None
            else self._semantic_service
        )
        if self._hybrid_service is not None:
            if rerank_in_stage1 and config_data is not None:
                # Bảo đảm reranker khớp với ConfigData nếu được bật động qua API
                resolved = self._resolve_reranker(config_data=config_data)
                if resolved is not None:
                    self._hybrid_service.reranker = resolved
            search_kwargs: dict[str, Any] = {
                "query": query_text,
                "top_k": top_k,
                "use_reranker": rerank_in_stage1,
            }
            if config_data is not None:
                search_kwargs.update(
                    {
                        "rrf_k": getattr(config_data, "hybrid_rrf_k", None),
                        "weight_semantic": getattr(
                            config_data, "hybrid_weight_semantic", None
                        ),
                        "weight_bm25": getattr(config_data, "hybrid_weight_bm25", None),
                        "reranker_min_candidates": getattr(
                            config_data, "reranker_min_candidates", None
                        ),
                        "reranker_candidate_multiplier": getattr(
                            config_data, "reranker_candidate_multiplier", None
                        ),
                        "fusion_mode": getattr(
                            config_data, "reranker_fusion_mode", None
                        ),
                        "fusion_alpha": getattr(
                            config_data, "reranker_fusion_alpha", None
                        ),
                        "reranker_batch_size": getattr(
                            config_data, "reranker_batch_size", None
                        ),
                        "reranker_max_length": getattr(
                            config_data, "reranker_max_length", None
                        ),
                    }
                )
            search_result = self._hybrid_service.search(**search_kwargs)
        else:
            search_result = searcher.search(query=query_text, top_k=top_k)

        latency_info = {
            "total_found": search_result.get("total_found", 0),
            "search_time_ms": search_result.get("search_time_ms", 0.0),
            "semantic_time_ms": search_result.get("semantic_time_ms", 0.0),
            "bm25_time_ms": search_result.get("bm25_time_ms", 0.0),
        }
        logger.info(
            "Hybrid Latency: %s", json.dumps(latency_info, ensure_ascii=False, indent=2)
        )
        logger.info(
            "Hybrid Search Result Keys: %s",
            json.dumps(list(search_result.keys()), ensure_ascii=False, indent=2),
        )

        seed_nodes: list[dict] = search_result.get("results") or search_result.get(
            "related_nodes", []
        )
        if not seed_nodes:
            logger.warning("Không tìm thấy seed node nào từ Hybrid Search.")
            return {
                "input": query_text,
                "relevant_laws": [],
                "relevant_documents": [],
                "flattened_with_descendants": [],
                "reranked_laws": [],
            }

        logger.info(
            "Hybrid Search Related Nodes Keys: %s",
            json.dumps(
                list(seed_nodes[0].keys()) if seed_nodes else [],
                ensure_ascii=False,
            ),
        )

        relevant_laws, relevant_documents = self._graph_traverse.build_relevant_laws(
            seed_nodes
        )
        logger.info(
            "Hybrid + Graph hoàn tất: %d law nodes, %d documents.",
            len(relevant_laws),
            len(relevant_documents),
        )

        relevant_laws = RetrievalUtil.add_descendents(relevant_laws=relevant_laws)
        flattened_with_descendants = RetrievalUtil.flatten_with_descendants(
            relevant_laws=relevant_laws
        )

        return {
            "input": query_text,
            "relevant_laws": relevant_laws,
            "relevant_documents": relevant_documents,
            "flattened_with_descendants": flattened_with_descendants,
            "reranked_laws": [],
        }

    def retrieve_hybrid_and_graph(
        self,
        query_text: str,
        top_k: int = 5,
        config_data: Optional[Any] = None,
    ) -> dict[str, Any]:
        """Luồng 1: Hybrid Search (+ Rerank cấp Điều) rồi mở rộng đồ thị Graph.

        Args:
            query_text: Câu hỏi người dùng.
            top_k: Số seed node lấy từ Hybrid/Semantic Search.
            config_data: Cấu hình động (`ConfigData`).

        Returns:
            dict: Payload gồm ``input``, ``relevant_laws``, ``relevant_documents``,
                ``flattened_with_descendants`` và ``reranked_laws`` (rỗng).
        """
        start_time = TimeUtil.start_time(
            func_name="RetrievalService.retrieve_hybrid_and_graph"
        )
        rerank_in_stage1 = (
            bool(getattr(config_data, "reranker_enabled", True))
            if config_data is not None
            else True
        )
        result = self._execute_hybrid_and_graph(
            query_text=query_text,
            top_k=top_k,
            config_data=config_data,
            rerank_in_stage1=rerank_in_stage1,
            log_label="hybrid + rerank + graph",
        )
        TimeUtil.end_time("RetrievalService.retrieve_hybrid_and_graph", start_time)
        return result

    def retrieve_hybrid_graph_and_rerank(
        self,
        query_text: str,
        top_k: int = 5,
        config_data: Optional[Any] = None,
        strategy: str = "smart",
        rerank_top_k: Optional[int] = 6,
        max_total_chars: Optional[int] = 4500,
    ) -> dict[str, Any]:
        """Luồng 2: Hybrid Search -> mở rộng đồ thị Graph -> Flat -> Rerank lại.

        Tắt rerank ở Stage 1 để chỉ chạy Cross-Encoder một lần sau khi gom các
        khối Khoản/Điểm/Điều từ Graph, trả về ``reranked_laws`` gọn sạch cho RAG.

        Args:
            query_text: Câu hỏi người dùng.
            top_k: Số seed node lấy từ Hybrid/Semantic Search.
            config_data: Cấu hình động (`ConfigData`).
            strategy: ``'smart'`` (gom từ ``descendants``) hoặc ``'raw'``.
            rerank_top_k: Số lượng mảnh tối đa giữ lại sau rerank.
            max_total_chars: Giới hạn tổng số ký tự đầu ra cho ``reranked_laws``.

        Returns:
            dict: Payload kèm ``reranked_laws`` đã xếp hạng và cắt gọn.
        """
        start_time = TimeUtil.start_time(
            func_name="RetrievalService.retrieve_hybrid_graph_and_rerank"
        )
        result = self._execute_hybrid_and_graph(
            query_text=query_text,
            top_k=top_k,
            config_data=config_data,
            rerank_in_stage1=False,
            log_label="hybrid + graph + rerank",
        )
        if result["relevant_laws"]:
            result["reranked_laws"] = self.rerank_post_flat(
                query_text=query_text,
                relevant_laws=result["relevant_laws"],
                config_data=config_data,
                strategy=strategy,
                top_k=rerank_top_k,
                max_total_chars=max_total_chars,
            )
        TimeUtil.end_time(
            "RetrievalService.retrieve_hybrid_graph_and_rerank", start_time
        )
        return result
