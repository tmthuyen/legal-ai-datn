import json
from typing import Any, Optional

from pydantic import BaseModel

from src.api.api_schemas import ConfigData
from src.common.custom_exception import CustomException
from src.graph.graph_service import LegalGraphService
from src.retrieval.graph_traverse import GraphTraverse
from src.retrieval.hybrid import HybridSearcher
from src.retrieval.legal_query_extractor import LegalQueryExtractor
from src.retrieval.reranker import CrossEncoderReranker
from src.retrieval.retrieval_util import KNOWN_DOCUMENT_IDS, RetrievalUtil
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
        self, config_data: Optional[ConfigData] = None
    ) -> Optional[CrossEncoderReranker]:
        """Lấy hoặc nạp động CrossEncoderReranker theo cấu hình `ConfigData`."""
        existing = (
            self._hybrid_service.reranker if self._hybrid_service is not None else None
        )
        if config_data is None:
            return existing
        if not config_data.reranker_enabled:
            return None

        target_model = config_data.reranker_model_name
        target_device = config_data.reranker_device
        target_backend = config_data.reranker_backend
        target_space = config_data.reranker_api_space
        target_api_name = config_data.reranker_api_name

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
            batch_size=config_data.reranker_batch_size,
            max_length=config_data.reranker_max_length,
            query_char_limit=config_data.reranker_query_char_limit,
            passage_char_limit=config_data.reranker_passage_char_limit,
            fusion_mode=config_data.reranker_fusion_mode,
            fusion_alpha=config_data.reranker_fusion_alpha,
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
        config_data: Optional[ConfigData] = None,
        strategy: Optional[str] = None,
        top_k: Optional[int] = None,
        short_article_char_limit: Optional[int] = None,
        include_legal_relations: bool = True,
        max_total_chars: Optional[int] = None,
        max_items_per_article: Optional[int] = None,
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
            max_items_per_article: Giới hạn số mảnh tối đa mỗi Điều ở lượt chọn ưu tiên đầu.
        """
        eff_strategy = strategy or (
            config_data.post_flat_strategy if config_data is not None else "smart"
        )
        eff_top_k = (
            top_k
            if top_k is not None
            else (config_data.post_flat_top_k if config_data is not None else 6)
        )
        eff_short_limit = (
            short_article_char_limit
            if short_article_char_limit is not None
            else (
                config_data.post_flat_short_article_char_limit
                if config_data is not None
                else 1800
            )
        )
        eff_max_chars = (
            max_total_chars
            if max_total_chars is not None
            else (
                config_data.post_flat_max_total_chars
                if config_data is not None
                else 4500
            )
        )
        eff_per_article_cap = (
            max_items_per_article
            if max_items_per_article is not None
            else (
                config_data.post_flat_max_items_per_article
                if config_data is not None
                else None
            )
        )

        candidates = RetrievalUtil.prepare_post_flat_candidates(
            relevant_laws=relevant_laws,
            mode=eff_strategy,
            short_article_char_limit=eff_short_limit,
            include_legal_relations=include_legal_relations,
        )
        reranker = self._resolve_reranker(config_data=config_data)
        return RetrievalUtil.rerank_post_flat_candidates(
            query_text=query_text,
            candidates=candidates,
            reranker=reranker,
            top_k=eff_top_k,
            max_total_chars=eff_max_chars,
            max_items_per_article=eff_per_article_cap,
            fusion_mode=config_data.reranker_fusion_mode if config_data else None,
            fusion_alpha=config_data.reranker_fusion_alpha if config_data else None,
            batch_size=config_data.reranker_batch_size if config_data else None,
            max_length=config_data.reranker_max_length if config_data else None,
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

    def _resolve_explicit_citation_seeds(
        self, query_text: str, limit: int = 3
    ) -> list[dict[str, Any]]:
        """Tìm nhanh node Điều/Khoản được trích dẫn rõ trong câu hỏi (kể cả gõ sai dấu)."""
        get_node = getattr(self._legal_graph_service, "get_node_by_id", None)
        if not callable(get_node):
            return []

        parsed = RetrievalUtil.parse_citation_references(query_text)
        if not parsed:
            return []

        matched_seeds: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for ref in parsed:
            article_num = ref["article"]
            doc_candidates = (
                (ref["document_id"],) if ref.get("document_id") else KNOWN_DOCUMENT_IDS
            )
            for doc_id in doc_candidates:
                article_id = f"{doc_id}_D{article_num}"
                if article_id in seen_ids:
                    continue
                node = get_node(article_id)
                if not node:
                    continue
                seen_ids.add(article_id)
                seed = dict(node)
                seed["score"] = 1.0
                seed["rank"] = len(matched_seeds) + 1
                seed["retrieval_source"] = "citation_match"
                matched_seeds.append(seed)
                if len(matched_seeds) >= limit:
                    return matched_seeds
        return matched_seeds

    def _execute_hybrid_and_graph(
        self,
        query_text: str,
        top_k: int,
        config_data: Optional[ConfigData],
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
                        "rrf_k": config_data.hybrid_rrf_k,
                        "weight_semantic": config_data.hybrid_weight_semantic,
                        "weight_bm25": config_data.hybrid_weight_bm25,
                        "reranker_min_candidates": config_data.reranker_min_candidates,
                        "reranker_candidate_multiplier": config_data.reranker_candidate_multiplier,
                        "fusion_mode": config_data.reranker_fusion_mode,
                        "fusion_alpha": config_data.reranker_fusion_alpha,
                        "reranker_batch_size": config_data.reranker_batch_size,
                        "reranker_max_length": config_data.reranker_max_length,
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

        hybrid_seeds: list[dict] = search_result.get("results") or search_result.get(
            "related_nodes", []
        )
        explicit_seeds = self._resolve_explicit_citation_seeds(query_text=query_text)
        if explicit_seeds:
            explicit_ids = {
                s.get("node_id") for s in explicit_seeds if s.get("node_id")
            }
            seed_nodes = list(explicit_seeds) + [
                s for s in hybrid_seeds if s.get("node_id") not in explicit_ids
            ]
            seed_nodes = seed_nodes[: max(top_k, len(explicit_seeds))]
        else:
            seed_nodes = hybrid_seeds

        if not seed_nodes:
            logger.warning("Không tìm thấy seed node nào từ Hybrid Search.")
            return {
                "input": query_text,
                "relevant_laws": [],
                "relevant_documents": [],
                "flattened_with_descendants": [],
                "reranked_laws": [],
                "final_relevant_laws": [],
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
            "final_relevant_laws": [],
        }

    def retrieve_hybrid_and_graph(
        self,
        query_text: str,
        top_k: int = 5,
        config_data: Optional[ConfigData] = None,
    ) -> dict[str, Any]:
        """Luồng 1: Hybrid Search (+ Rerank cấp Điều) rồi mở rộng đồ thị Graph.

        Args:
            query_text: Câu hỏi người dùng.
            top_k: Số seed node lấy từ Hybrid/Semantic Search.
            config_data: Cấu hình động (`ConfigData`).

        Returns:
            dict: Payload gồm ``input``, ``relevant_laws``, ``relevant_documents``,
                ``flattened_with_descendants``, ``reranked_laws`` (rỗng) và ``final_relevant_laws``.
        """
        start_time = TimeUtil.start_time(
            func_name="RetrievalService.retrieve_hybrid_and_graph"
        )
        rerank_in_stage1 = (
            config_data.reranker_enabled if config_data is not None else True
        )
        result = self._execute_hybrid_and_graph(
            query_text=query_text,
            top_k=top_k,
            config_data=config_data,
            rerank_in_stage1=rerank_in_stage1,
            log_label="hybrid + rerank + graph",
        )
        result["final_relevant_laws"] = RetrievalUtil.format_relevant_laws(
            relevant_laws=result["relevant_laws"]
        )
        TimeUtil.end_time("RetrievalService.retrieve_hybrid_and_graph", start_time)
        return result

    def retrieve_hybrid_graph_and_rerank(
        self,
        query_text: str,
        top_k: int = 5,
        config_data: Optional[ConfigData] = None,
        strategy: Optional[str] = None,
        rerank_top_k: Optional[int] = None,
        max_total_chars: Optional[int] = None,
    ) -> dict[str, Any]:
        """Luồng 2: Hybrid Search -> mở rộng đồ thị Graph -> Flat -> Rerank lại.

        Tắt rerank ở Stage 1 để chỉ chạy Cross-Encoder một lần sau khi gom các
        khối Khoản/Điểm/Điều từ Graph, trả về ``reranked_laws`` và ``final_relevant_laws`` gọn sạch cho RAG.

        Args:
            query_text: Câu hỏi người dùng.
            top_k: Số seed node lấy từ Hybrid/Semantic Search.
            config_data: Cấu hình động (`ConfigData`).
            strategy: ``'smart'`` hoặc ``'raw'`` (mặc định đọc từ ``config_data``).
            rerank_top_k: Số lượng mảnh tối đa sau rerank (mặc định từ ``config_data``).
            max_total_chars: Giới hạn ký tự cho ``reranked_laws`` (mặc định từ ``config_data``).

        Returns:
            dict: Payload kèm ``reranked_laws`` và ``final_relevant_laws`` đã xếp hạng, gom nhóm và cắt gọn.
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
            result["final_relevant_laws"] = RetrievalUtil.format_reranked_laws(
                reranked_laws=result["reranked_laws"]
            )
        TimeUtil.end_time(
            "RetrievalService.retrieve_hybrid_graph_and_rerank", start_time
        )
        return result

    def retrieve_mixed(
        self,
        query_text: str,
        top_k: Optional[int] = None,
        config_data: Optional[ConfigData] = None,
    ) -> dict[str, Any]:
        """Điểm vào thống nhất cho client/RAG: tự chọn nhánh theo `config_data` và trả `final_relevant_laws`.

        Args:
            query_text (str): Câu hỏi người dùng.
            top_k (Optional[int], optional): top k node liên quan. Defaults to None.
            config_data (Optional[ConfigData], optional): Cấu hình truy xuất. Defaults to None.

        Returns:
            Kết quả truy xuất (input, final_relevant_laws, relevant_documents, relevant_laws, flattened_with_descendants, reranked_laws).

        """
        function_name = self.retrieve_mixed.__name__

        start_time = TimeUtil.start_time(func_name=function_name)
        logger.info(f"[{function_name}] Nhận câu hỏi và truy vấn: {query_text}")

        if config_data is not None:
            logger.debug(
                f"[{function_name}] Cấu hình truy xuất: {json.dumps(config_data.model_dump(), ensure_ascii=False, indent=2)}"
            )
        else:
            logger.debug(f"[{function_name}] Không có ConfigData; dùng mặc định.")

        stage = config_data.rerank_stage if config_data is not None else "post_flat"
        resolved_top_k = (
            top_k
            if top_k is not None
            else (config_data.retrieval_top_k if config_data is not None else 5)
        )

        flow_result: dict = {}

        if stage == "stage1":
            logger.info(f"[{function_name}] Chạy luồng Stage 1")
            flow_result = self.retrieve_hybrid_and_graph(
                query_text=query_text,
                top_k=resolved_top_k,
                config_data=config_data,
            )

        else:
            logger.info(f"[{function_name}] Chạy luồng post flat (Stage 2)")

            flow_result = self.retrieve_hybrid_graph_and_rerank(
                query_text=query_text,
                top_k=resolved_top_k,
                config_data=config_data,
            )

        # keys
        logger.info(
            f"[{function_name}] Kết quả Retrieval keys: %s",
            json.dumps(list(flow_result.keys()), ensure_ascii=False, indent=2),
        )

        final_laws = flow_result.get("final_relevant_laws", [])
        relevant_documents = flow_result.get("relevant_documents", [])

        result = {
            "input": query_text,
            "final_relevant_laws": final_laws,
            "relevant_documents": RetrievalUtil.format_relevant_documents(
                relevant_documents=relevant_documents
            ),
            "relevant_laws": flow_result.get("relevant_laws", []),
            "flattened_with_descendants": flow_result.get(
                "flattened_with_descendants", []
            ),
            "reranked_laws": flow_result.get("reranked_laws", []),
        }

        TimeUtil.end_time(func_name=function_name, start_time=start_time)

        return result
