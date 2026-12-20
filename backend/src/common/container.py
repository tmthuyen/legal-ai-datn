"""
container.py
Composition root: khởi tạo và giữ các service dùng chung cho toàn tiến trình.

Mục đích:
- Gom một chỗ duy nhất việc wiring service (Neo4j, graph, embedding, semantic, model, retrieval)
  để API và script tái sử dụng, tránh lặp cấu hình ở từng client.
- `build_services` nạp model ngay khi được gọi (model nạp một lần, dùng cho mọi request).
"""

from dataclasses import dataclass
from typing import Optional

import torch

from src.common.setting_config import Settings, get_settings
from src.graph.embedder import NodeEmbedder
from src.graph.graph_repository import LegalGraphRepository
from src.graph.graph_service import LegalGraphService
from src.graph.neo4j_client import Neo4jClient
from src.models.legal_model import LegalReasoningModel
from src.rag.conversation_service import ConversationService
from src.rag.db import create_session_factory
from src.rag.llm_service import LegalLLMFactory
from src.rag.rag_run_store import RAGRunStore
from src.rag.rag_service import LegalRAGAdapterService, LegalRAGService
from src.reasoning.rule_service import RuleService
from src.retrieval.graph_traverse import GraphTraverse
from src.retrieval.hybrid import BM25Searcher, HybridSearcher
from src.retrieval.legal_query_extractor import LegalQueryExtractor
from src.retrieval.reranker import CrossEncoderReranker
from src.retrieval.retrieval_service import RetrievalService
from src.retrieval.semantic import SemanticSearcher
from src.utils.logger import setup_logger
from src.utils.time_util import TimeUtil

logger = setup_logger("container", "container.log")


def build_embedding_pipeline(args):
    """Wiring pipeline embedding; chế độ Chroma/Qdrant không cần kết nối Neo4j."""
    from src.vector.embedding_pipeline import run_embedding_pipeline

    settings = get_settings()
    client = None
    if args.store in ("neo4j", "dual") and not args.dry_run:
        client = Neo4jClient(
            uri=settings.neo4j_uri,
            username=settings.neo4j_username,
            password=settings.neo4j_password,
            database=settings.neo4j_database,
        )
    embedder = NodeEmbedder(batch_size=args.batch_size)

    def store_factory(model_name, dimension):
        """Tạo persistent store theo cấu hình chung hoặc theo tham số --store."""
        target_store = getattr(args, "store", None)
        if target_store == "qdrant" or (
            target_store in ("dual", "vector") and settings.vector_backend == "qdrant"
        ):
            from src.vector.qdrant_store import QdrantVectorStore

            location = settings.qdrant_url or settings.qdrant_path
            meta_file = settings.qdrant_path / f"{settings.qdrant_collection}_meta.json"
            return QdrantVectorStore(
                location,
                settings.qdrant_collection,
                model_name,
                dimension,
                meta_path=meta_file,
            )
        elif target_store == "chroma" or (
            target_store in ("dual", "vector") and settings.vector_backend == "chroma"
        ):
            from src.vector.chroma_store import ChromaVectorStore

            return ChromaVectorStore(
                settings.chroma_path, settings.chroma_collection, model_name, dimension
            )
        if settings.vector_backend == "qdrant":
            from src.vector.qdrant_store import QdrantVectorStore

            location = settings.qdrant_url or settings.qdrant_path
            meta_file = settings.qdrant_path / f"{settings.qdrant_collection}_meta.json"
            return QdrantVectorStore(
                location,
                settings.qdrant_collection,
                model_name,
                dimension,
                meta_path=meta_file,
            )
        from src.vector.chroma_store import ChromaVectorStore

        return ChromaVectorStore(
            settings.chroma_path, settings.chroma_collection, model_name, dimension
        )

    return run_embedding_pipeline, client, embedder, store_factory


@dataclass
class AppServices:
    """Tập hợp service dùng chung, khởi tạo một lần và tái sử dụng cho mọi request.

    Attributes:
        settings: Cấu hình ứng dụng đã dùng để khởi tạo service.
        neo4j_client: Client kết nối Neo4j.
        graph_repository: Repository truy vấn đồ thị.
        graph_service: Service nghiệp vụ trên đồ thị.
        embedder: Bộ sinh embedding cho query/passage.
        semantic_service: Service tìm kiếm ngữ nghĩa trên vector index.
        legal_model: Mô hình suy luận pháp luật đã fine-tune.
        query_extractor: Bộ trích xuất phân cấp luật từ câu hỏi.
        retrieval_service: Orchestrator pipeline Retrieval V1.
        rule_service: Service truy xuất và đánh giá legal rule.
    """

    settings: Settings
    neo4j_client: Neo4jClient
    graph_repository: LegalGraphRepository
    graph_service: LegalGraphService
    embedder: NodeEmbedder
    semantic_service: SemanticSearcher
    legal_model: LegalReasoningModel
    query_extractor: LegalQueryExtractor
    retrieval_service: RetrievalService
    rule_service: RuleService
    vector_store: object = None
    bm25_service: Optional[BM25Searcher] = None
    reranker_service: Optional[CrossEncoderReranker] = None
    hybrid_service: Optional[HybridSearcher] = None
    legal_rag_service: LegalRAGService | LegalRAGAdapterService = (
        None  # LegalRAGService, chưa nạp model
    )
    conversation_service: ConversationService | None = None
    db_session_factory: object = None

    def close(self) -> None:
        """Giải phóng tài nguyên dùng chung (đóng kết nối Neo4j)."""
        logger.info("Đóng tài nguyên service dùng chung.")
        self.neo4j_client.close()
        if self.vector_store is not None:
            self.vector_store.close()


def build_services(
    settings: Optional[Settings] = None,
    config_data: Optional[object] = None,
) -> AppServices:
    """Khởi tạo toàn bộ service dùng chung dựa trên cấu hình.

    Hàm nạp sẵn embedding model vào bộ nhớ; mô hình suy luận được nạp ngay trong
    constructor của `LegalReasoningModel`.

    Args:
        settings: Cấu hình ứng dụng. Nếu None, lấy từ `get_settings()`.

    Returns:
        AppServices đã sẵn sàng sử dụng.
    """
    settings = settings or get_settings()

    start_time = TimeUtil.start_time(func_name="Build App Services")

    logger.info("Khởi tạo Neo4j client (%s).", settings.neo4j_uri)
    neo4j_client = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )

    graph_repository = LegalGraphRepository(db=neo4j_client)
    graph_service = LegalGraphService(repository=graph_repository)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    logger.info("Device được chọn tự động: %s", device)

    logger.info(
        "Nạp embedding model: %s (device=%s)", settings.embedding_model_name, device
    )
    embedder = NodeEmbedder(
        model_name=settings.embedding_model_name,
        device=device,
        batch_size=settings.embedding_batch_size,
    )
    embedder.load_model()
    vector_store = None
    if settings.vector_backend == "qdrant":
        from src.vector.qdrant_store import QdrantVectorStore

        location = settings.qdrant_url or settings.qdrant_path
        meta_file = settings.qdrant_path / f"{settings.qdrant_collection}_meta.json"
        vector_store = QdrantVectorStore(
            location,
            settings.qdrant_collection,
            embedder.model_name,
            embedder.dimension,
            create=False,
            meta_path=meta_file,
        )
        if not vector_store.count():
            vector_store.close()
            neo4j_client.close()
            raise ValueError("Qdrant collection chưa được populate.")
    elif settings.vector_backend == "chroma":
        from src.vector.chroma_store import ChromaVectorStore

        vector_store = ChromaVectorStore(
            settings.chroma_path,
            settings.chroma_collection,
            embedder.model_name,
            embedder.dimension,
            create=False,
        )
        if not vector_store.count():
            vector_store.close()
            neo4j_client.close()
            raise ValueError("Chroma collection chưa được populate.")
    semantic_service = SemanticSearcher(
        neo4j_client=neo4j_client, embedder=embedder, vector_store=vector_store
    )

    logger.info("Khởi tạo BM25 lexical searcher...")
    bm25_service = BM25Searcher(neo4j_client=neo4j_client, vector_store=vector_store)

    rr_enabled = (
        bool(getattr(config_data, "reranker_enabled", settings.reranker_enabled))
        if config_data is not None
        else settings.reranker_enabled
    )
    rr_model_name = (
        getattr(config_data, "reranker_model_name", None)
        or settings.reranker_model_name
    )
    rr_device = (
        getattr(config_data, "reranker_device", None) or settings.reranker_device
    )
    rr_batch_size = (
        getattr(config_data, "reranker_batch_size", None)
        or settings.reranker_batch_size
    )
    rr_max_length = (
        getattr(config_data, "reranker_max_length", None)
        or settings.reranker_max_length
    )
    rr_query_char_limit = (
        getattr(
            config_data, "reranker_query_char_limit", settings.reranker_query_char_limit
        )
        if config_data is not None
        else settings.reranker_query_char_limit
    )
    rr_passage_char_limit = (
        getattr(
            config_data,
            "reranker_passage_char_limit",
            settings.reranker_passage_char_limit,
        )
        if config_data is not None
        else settings.reranker_passage_char_limit
    )
    rr_fusion_mode = (
        getattr(config_data, "reranker_fusion_mode", None)
        or settings.reranker_fusion_mode
    )
    rr_fusion_alpha = (
        getattr(config_data, "reranker_fusion_alpha", settings.reranker_fusion_alpha)
        if config_data is not None
        else settings.reranker_fusion_alpha
    )
    rr_min_candidates = (
        getattr(
            config_data, "reranker_min_candidates", settings.reranker_min_candidates
        )
        if config_data is not None
        else settings.reranker_min_candidates
    )
    hy_rrf_k = (
        getattr(config_data, "hybrid_rrf_k", settings.hybrid_rrf_k)
        if config_data is not None
        else settings.hybrid_rrf_k
    )
    hy_w_sem = (
        getattr(config_data, "hybrid_weight_semantic", settings.hybrid_weight_semantic)
        if config_data is not None
        else settings.hybrid_weight_semantic
    )
    hy_w_bm25 = (
        getattr(config_data, "hybrid_weight_bm25", settings.hybrid_weight_bm25)
        if config_data is not None
        else settings.hybrid_weight_bm25
    )

    rr_backend = (
        getattr(config_data, "reranker_backend", None) or settings.reranker_backend
    )
    rr_api_space = (
        getattr(config_data, "reranker_api_space", None) or settings.reranker_api_space
    )
    rr_api_name = (
        getattr(config_data, "reranker_api_name", None) or settings.reranker_api_name
    )

    reranker_service: Optional[CrossEncoderReranker] = None
    if rr_enabled:
        logger.info(
            "Nạp Cross-Encoder Reranker: %s (backend=%s, fusion=%s, alpha=%.2f, min_candidates=%d)",
            rr_model_name,
            rr_backend,
            rr_fusion_mode,
            rr_fusion_alpha,
            rr_min_candidates,
        )
        reranker_service = CrossEncoderReranker(
            model_name=rr_model_name,
            device=rr_device or device,
            batch_size=rr_batch_size,
            max_length=rr_max_length,
            query_char_limit=rr_query_char_limit,
            passage_char_limit=rr_passage_char_limit,
            fusion_mode=rr_fusion_mode,
            fusion_alpha=rr_fusion_alpha,
            backend=rr_backend,
            api_space=rr_api_space,
            api_name=rr_api_name,
        )
        try:
            reranker_service.load_model()
        except Exception as exc:
            if rr_backend == "gradio_api":
                logger.warning(
                    "Chưa kết nối được Gradio Reranker Space lúc khởi động (%s); sẽ thử lại khi có truy vấn.",
                    exc,
                )
            else:
                raise

    logger.info(
        "Khởi tạo Hybrid searcher (Semantic=%.2f + BM25=%.2f với RRF k=%d%s)...",
        hy_w_sem,
        hy_w_bm25,
        hy_rrf_k,
        "+Rerank" if reranker_service else "",
    )
    hybrid_service = HybridSearcher(
        semantic_searcher=semantic_service,
        bm25_searcher=bm25_service,
        default_rrf_k=hy_rrf_k,
        weight_semantic=hy_w_sem,
        weight_bm25=hy_w_bm25,
        reranker=reranker_service,
    )

    legal_model = None
    if legal_model is None:
        logger.warning(
            "LegalReasoningModel chưa được nạp. "
            "Các chức năng trích xuất phân cấp luật từ câu truy vấn sẽ chỉ dựa trên regex."
        )
    else:
        logger.info("Đã nạp reasoning model: %s", settings.hf_model_id)

    query_extractor = LegalQueryExtractor(legal_model=legal_model)
    graph_traverse = GraphTraverse(graph_service=graph_service)

    retrieval_service = RetrievalService(
        legal_graph_service=graph_service,
        legal_query_extractor=query_extractor,
        semantic_service=semantic_service,
        hybrid_service=hybrid_service,
        graph_traverse=graph_traverse,
    )

    rule_service = RuleService()

    legal_llm_service = LegalLLMFactory.create_service(
        legal_llm_type=settings.legal_llm_type,
        endpoint_url=settings.legal_gradio_endpoint_url,
        base_url=settings.legal_base_url,
        model_name=settings.legal_model_name,
        api_key=settings.legal_api_key,
    )

    legal_rag_service = LegalRAGAdapterService(
        retrieval_service=retrieval_service,
        rule_service=rule_service,
        legal_llm_service=legal_llm_service,
        task_params=config_data.task_params if config_data is not None else None,
    )
    conversation_service = ConversationService()

    db_session_factory = None
    try:
        db_session_factory = create_session_factory(settings=settings)
        logger.info("Đã khởi tạo DB session factory cho RAG.")
    except Exception as exc:
        logger.warning("Không khởi tạo được DB session factory: %s", exc)

    logger.info("Khởi tạo service dùng chung hoàn tất.")

    TimeUtil.end_time(func_name="Build App Services", start_time=start_time)

    return AppServices(
        settings=settings,
        neo4j_client=neo4j_client,
        graph_repository=graph_repository,
        graph_service=graph_service,
        embedder=embedder,
        semantic_service=semantic_service,
        legal_model=legal_model,
        query_extractor=query_extractor,
        retrieval_service=retrieval_service,
        rule_service=rule_service,
        vector_store=vector_store,
        bm25_service=bm25_service,
        reranker_service=reranker_service,
        hybrid_service=hybrid_service,
        legal_rag_service=legal_rag_service,
        conversation_service=conversation_service,
        db_session_factory=db_session_factory,
    )
