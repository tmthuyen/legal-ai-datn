"""
api_schemas.py
Định nghĩa envelope phản hồi chuẩn và các payload cho từng API.

Quy ước (xem `docs/RULES.md` mục 5):
- Thành công: `SuccessResponse[T]` = {success, statusCode, message, result}.
- Thất bại:   `ErrorResponse`      = {success, statusCode, message, path, errors}.
- HTTP status code luôn bằng `statusCode` trong body.
"""

from typing import Any, Generic, Literal, Optional, TypeVar, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class CamelModel(BaseModel):
    """Base model cho payload external dùng camelCase."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SuccessResponse(CamelModel, Generic[T]):
    """Envelope cho response thành công."""

    success: Literal[True] = True
    status_code: int = 200
    message: str = "Thành công"
    result: T


class ErrorResponse(CamelModel):
    """Envelope cho response thất bại."""

    success: Literal[False] = False
    status_code: int = 500
    message: str = "Lỗi hệ thống"
    path: str = ""
    errors: list[str] = Field(default_factory=list)


class PaginationMeta(CamelModel):
    """Metadata phân trang cho response danh sách."""

    total: int
    page: int
    limit: int
    total_pages: int


class PaginatedResponse(CamelModel, Generic[T]):
    """Envelope cho response danh sách có phân trang."""

    success: Literal[True] = True
    status_code: int = 200
    message: str = "Lấy danh sách thành công"
    result: list[T]
    pagination: PaginationMeta


class ApiResponse:
    """Alias generic cho `response_model`: `ApiResponse[T]` → envelope thành công/lỗi.

    Không khởi tạo trực tiếp; chỉ dùng trong khai báo route, ví dụ
    `response_model=ApiResponse[RetrievalResult]`. Việc này giữ đúng cú pháp
    `ApiResponse[T]` dù pydantic xoá `TypeVar` khi ghép Union.
    """

    def __class_getitem__(cls, item: Any) -> Any:
        """Trả về Union envelope thành công (theo `item`) hoặc envelope lỗi."""
        return Union[SuccessResponse[item], ErrorResponse]


class RetrievalRequest(BaseModel):
    """Body request cho endpoint retrieval."""

    input: str = Field(
        ...,
        min_length=1,
        description="Câu hỏi người dùng",
    )
    top_k: Optional[int] = Field(
        default=None,
        ge=1,
        le=10,
        description="Số lượng kết quả truy xuất luật",
    )


class QuestionAnsweringRequest(BaseModel):
    """Body request cho endpoint question answering legacy."""

    input: str = Field(
        ...,
        min_length=1,
        description="Câu hỏi người dùng",
    )
    mode: Literal["content", "scenario"] = Field(
        default="content",
        description="Loại hỏi đáp: content hoặc scenario",
    )


class QuestionAnsweringResult(BaseModel):
    """Kết quả pipeline QA đầy đủ đồng bộ (legacy)."""

    run_id: str = Field(..., description="Mã định danh lượt chạy.")
    input: str = Field(..., description="Câu hỏi đã chuẩn hoá.")
    mode: Literal["content", "scenario"] = Field(..., description="Chế độ trả lời.")
    answer: str = Field(..., description="Câu trả lời cuối cùng.")
    relevant_laws: list[dict] = Field(
        default_factory=list, description="Căn cứ pháp luật đã dùng."
    )
    relevant_documents: list[dict] = Field(
        default_factory=list, description="Văn bản liên quan."
    )
    citations: list[dict] = Field(
        default_factory=list, description="Căn cứ được trích dẫn trong câu trả lời."
    )
    usage: dict = Field(default_factory=dict, description="Thông tin thời gian xử lý.")


class HealthData(BaseModel):
    """Payload trạng thái sẵn sàng và tài nguyên của dịch vụ."""

    status: str = Field(..., description="Trạng thái tổng quát của dịch vụ.")
    app_name: str = Field(..., description="Tên ứng dụng.")
    app_version: str = Field(..., description="Phiên bản ứng dụng.")
    services_ready: bool = Field(
        ..., description="Service dùng chung đã được nạp vào app state chưa."
    )
    neo4j_connected: bool = Field(..., description="Kết nối Neo4j có khả dụng không.")
    cpu_percent: Optional[float] = Field(
        default=None, description="Phần trăm CPU đang sử dụng."
    )
    ram_used_mb: Optional[float] = Field(default=None, description="RAM đã dùng (MB).")
    ram_total_mb: Optional[float] = Field(
        default=None, description="Tổng RAM hệ thống (MB)."
    )
    ram_percent: Optional[float] = Field(
        default=None, description="Phần trăm RAM đang sử dụng."
    )
    uptime_seconds: Optional[float] = Field(
        default=None, description="Thời gian hệ thống đã hoạt động (giây)."
    )


class RetrievalResult(BaseModel):
    """Payload kết quả pipeline Retrieval V1 (6 key đặc tả)."""

    input: str = Field(..., description="Câu hỏi gốc của người dùng.")
    extracted_hierarchy: Optional[dict[str, Any]] = Field(
        default=None, description="Phân cấp luật parse được từ câu hỏi."
    )
    node_information: Optional[dict[str, Any]] = Field(
        default=None, description="Thông tin node đích parse được từ câu hỏi."
    )
    related_documents: list[dict[str, Any]] = Field(
        default_factory=list, description="Danh sách văn bản liên quan."
    )
    related_nodes: list[dict[str, Any]] = Field(
        default_factory=list, description="Danh sách node liên quan."
    )
    relationships: list[dict[str, Any]] = Field(
        default_factory=list, description="Danh sách quan hệ giữa các node liên quan."
    )


class LegalNodeReference(BaseModel):
    """Tham chiếu gọn tới một node luật."""

    node_id: str = Field(..., description="Mã định danh node.")
    label: str = Field(..., description="Loại node (Document, Chapter, Article...).")
    number: Optional[Union[str, int]] = Field(
        default=None, description="Số hiệu (int với Article/Clause, str với cấp khác)."
    )
    title: Optional[str] = Field(default=None, description="Tiêu đề node.")
    text: Optional[str] = Field(
        default=None, description="Nội dung ngắn của Khoản/Điểm."
    )
    full_text: Optional[str] = Field(
        default=None, description="Toàn văn, chỉ có ở Article."
    )
    document_id: Optional[str] = Field(default=None, description="Văn bản chứa node.")
    parent_id: Optional[str] = Field(default=None, description="Node cha trực tiếp.")
    citation: Optional[str] = Field(
        default=None, description="Trích dẫn tuyệt đối của node."
    )


class LegalRelationship(BaseModel):
    """Một cạnh quan hệ tính từ node luật gốc."""

    relation_type: str = Field(
        ..., description="CONTAINS, REFERENCES, IMPLEMENTS, INTERPRETED_BY..."
    )
    direction: Literal["OUTGOING", "INCOMING"] = Field(
        ..., description="OUTGOING: từ node gốc đi ra; INCOMING: đi vào node gốc."
    )
    related_node: LegalNodeReference = Field(
        ..., description="Node ở đầu bên kia của quan hệ."
    )


class HybridGraphLawNode(LegalNodeReference):
    """Node luật trúng tuyển từ Hybrid Search kèm điểm và quan hệ lân cận."""

    score: float = Field(..., description="Điểm dùng để xếp hạng (RRF).")
    rank: int = Field(..., ge=1, description="Thứ hạng 1-indexed.")
    rrf_score: float = Field(..., description="Điểm RRF gốc.")
    semantic_rank: Optional[int] = Field(
        default=None, description="Hạng nhánh semantic."
    )
    bm25_rank: Optional[int] = Field(default=None, description="Hạng nhánh BM25.")
    retrieval_source: str = Field(
        ...,
        description="hybrid[semantic+bm25] | hybrid[semantic_only] | hybrid[bm25_only].",
    )
    relationships: list[LegalRelationship] = Field(
        default_factory=list, description="Quan hệ phân cấp và pháp lý của node."
    )


class LegalDocumentReference(BaseModel):
    """Văn bản gốc chứa các node luật liên quan."""

    node_id: str = Field(..., description="Mã định danh văn bản.")
    label: str = Field(default="Document", description="Loại node.")
    document_id: Optional[str] = Field(default=None, description="Mã văn bản.")
    title: Optional[str] = Field(default=None, description="Tên văn bản.")
    number: Optional[str] = Field(default=None, description="Số hiệu văn bản.")
    document_type: Optional[str] = Field(default=None, description="Loại văn bản.")
    effective_from: Optional[str] = Field(default=None, description="Ngày có hiệu lực.")
    effective_to: Optional[str] = Field(default=None, description="Ngày hết hiệu lực.")
    status: Optional[str] = Field(default=None, description="Trạng thái hiệu lực.")
    citation: Optional[str] = Field(
        default=None, description="Trích dẫn tuyệt đối của văn bản."
    )


class HybridGraphResult(BaseModel):
    """Payload kết quả Hybrid Search + Graph Traverse."""

    input: str = Field(..., description="Câu hỏi gốc của người dùng.")
    relevant_laws: list[dict] = Field(
        default_factory=list, description="Node luật liên quan kèm quan hệ lân cận."
    )
    relevant_documents: list[dict] = Field(
        default_factory=list, description="Văn bản gốc chứa các node luật trên."
    )
    flattened_with_descendants: list[dict] = Field(
        default_factory=list,
        description="Danh sách node luật đã trải phẳng kèm con cháu.",
    )
    reranked_laws: list[dict] = Field(
        default_factory=list,
        description="Danh sách ứng viên đã lọc/rerank sau bước trải phẳng.",
    )
    final_relevant_laws: list[dict] = Field(
        default_factory=list,
        description="Danh sách điều luật cuối cùng đã chuẩn hóa dạng trực tiếp cho RAG và client.",
    )


# CONFIG


class ConfigData(BaseModel):
    """Cấu hình runtime cho retrieval/rerank."""

    app_name: str = "Legal AI"
    app_version: str = "1.0.0"

    # retrieval configurations
    retrieval_top_k: int = 5
    qa_retrieval_top_k: int = 5

    # Hybrid Search (Weighted RRF Stage 1) configurations
    hybrid_rrf_k: int = 60
    hybrid_weight_semantic: float = 0.7
    hybrid_weight_bm25: float = 0.3

    # Reranker (Cross-Encoder) configurations
    reranker_enabled: bool = True
    reranker_backend: Literal["local", "gradio_api"] = "local"
    reranker_api_space: str = "tmtdev/bge-reranker-v2-m3-api"
    reranker_api_name: str = "/rerank"
    reranker_model_name: str = "BAAI/bge-reranker-v2-m3"
    reranker_device: Optional[str] = None
    reranker_batch_size: int = 8
    reranker_max_length: int = 2304
    reranker_query_char_limit: int = 0
    reranker_passage_char_limit: int = 0
    reranker_candidate_multiplier: int = 3
    reranker_min_candidates: int = 30
    reranker_fusion_mode: Literal["none", "minmax", "rank_fusion"] = "minmax"
    reranker_fusion_alpha: float = 0.4

    # Post-flat / Retrieval rerank flow configurations
    rerank_stage: Literal["post_flat", "stage1"] = "post_flat"
    post_flat_strategy: Literal["smart", "raw"] = "smart"
    post_flat_top_k: int = 6
    post_flat_max_total_chars: int = 4500
    post_flat_short_article_char_limit: int = 1800
    post_flat_max_items_per_article: Optional[int] = 2

    task_params: dict[str, dict] = {
        "legal_fact_extraction": {},
        "legal_question_answering": {},
        "legal_question_anwsering_with_verification": {},
    }

    # serving
    serving: dict[str, Any] = {
        "fact_api": "",
        "answer_api": "",
    }


class UpdateConfigData(BaseModel):
    """Payload cập nhật cấu hình runtime (partial)."""

    app_name: Optional[str] = None
    app_version: Optional[str] = None

    retrieval_top_k: Optional[int] = None
    qa_retrieval_top_k: Optional[int] = None

    hybrid_rrf_k: Optional[int] = None
    hybrid_weight_semantic: Optional[float] = None
    hybrid_weight_bm25: Optional[float] = None

    reranker_enabled: Optional[bool] = None
    reranker_backend: Optional[Literal["local", "gradio_api"]] = None
    reranker_api_space: Optional[str] = None
    reranker_api_name: Optional[str] = None
    reranker_model_name: Optional[str] = None
    reranker_device: Optional[str] = None
    reranker_batch_size: Optional[int] = None
    reranker_max_length: Optional[int] = None
    reranker_query_char_limit: Optional[int] = None
    reranker_passage_char_limit: Optional[int] = None
    reranker_candidate_multiplier: Optional[int] = None
    reranker_min_candidates: Optional[int] = None
    reranker_fusion_mode: Optional[Literal["none", "minmax", "rank_fusion"]] = None
    reranker_fusion_alpha: Optional[float] = None

    rerank_stage: Optional[Literal["post_flat", "stage1"]] = None
    post_flat_strategy: Optional[Literal["smart", "raw"]] = None
    post_flat_top_k: Optional[int] = None
    post_flat_max_total_chars: Optional[int] = None
    post_flat_short_article_char_limit: Optional[int] = None
    post_flat_max_items_per_article: Optional[int] = None

    task_params: dict[str, dict]
    serving: dict[str, Any]


# =====================
# V2 QA contract models
# =====================


class RagCitation(CamelModel):
    """Trích dẫn pháp luật trả về cho client."""

    citation_id: int
    node_id: str
    document_id: str
    document_name: Optional[str] = None
    parent_id: Optional[str] = None
    title: Optional[str] = None
    citation: str
    content: str


class RelevantDocument(CamelModel):
    """Thông tin văn bản liên quan trả về cho client."""

    document_id: str
    document_name: Optional[str] = None
    number: Optional[str] = None
    title: Optional[str] = None
    citation: Optional[str] = None
    effective_from: Optional[str] = None
    status: Optional[str] = None


class RagUsage(CamelModel):
    """Thông tin usage của lần chạy RAG."""

    latency_ms: float


class RagConversationResponse(CamelModel):
    """Thông tin hội thoại RAG trả về cho client."""

    id: str
    user_id: Optional[str] = None
    title: str
    mode: Literal["content", "scenario"]
    created_at: str
    updated_at: str


FEEDBACK_REASON_VALUES = (
    "sai_can_cu",
    "thieu_du_kien",
    "ket_luan_sai",
    "khong_lien_quan",
    "khac",
)


class QaFeedbackUpsertRequest(CamelModel):
    """Body tạo hoặc cập nhật feedback cho một câu trả lời assistant."""

    rating: Literal["up", "down"]
    reason: Optional[
        Literal[
            "sai_can_cu",
            "thieu_du_kien",
            "ket_luan_sai",
            "khong_lien_quan",
            "khac",
        ]
    ] = None
    comment: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, value: Optional[str]) -> Optional[str]:
        """Chuẩn hóa comment và bỏ giá trị chỉ có khoảng trắng.

        Args:
            value: Nội dung comment đầu vào.

        Returns:
            Optional[str]: Comment đã trim hoặc None.

        Raises:
            ValueError: Khi comment vượt quá 1000 ký tự sau khi trim.
        """
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        if len(trimmed) > 1000:
            raise ValueError("comment không được vượt quá 1000 ký tự")
        return trimmed


class QaFeedbackResponse(CamelModel):
    """Thông tin feedback của user cho một tin nhắn assistant."""

    id: str
    message_id: str
    conversation_id: str
    rating: Literal["up", "down"]
    reason: Optional[str] = None
    comment: Optional[str] = None
    created_at: str
    updated_at: str


class RagMessageResponse(CamelModel):
    """Thông tin tin nhắn RAG trả về cho client."""

    id: str
    conversation_id: str
    sender: Literal["user", "assistant"]
    content: str
    citations: Optional[list[RagCitation]] = None
    metadata: Optional[dict[str, Any]] = None
    feedback: Optional[QaFeedbackResponse] = None
    created_at: str


class QaRunSummaryResponse(CamelModel):
    """Thông tin tóm tắt một run RAG của hội thoại."""

    run_code: str
    assistant_message_id: Optional[str] = None
    mode: Literal["content", "scenario"]
    status: str
    latency_ms: Optional[float] = None
    created_at: str
    completed_at: Optional[str] = None


class QaRunStepResponse(CamelModel):
    """Thông tin một bước trong run RAG."""

    step_order: int
    step_name: str
    status: str
    latency_ms: Optional[float] = None
    output_data: Optional[dict[str, Any]] = None
    stats: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None


class QaRunDetailResponse(CamelModel):
    """Thông tin chi tiết một run RAG kèm các bước xử lý."""

    run_code: str
    conversation_id: Optional[str] = None
    assistant_message_id: Optional[str] = None
    mode: Literal["content", "scenario"]
    status: str
    input: str
    answer: Optional[str] = None
    latency_ms: Optional[float] = None
    error_message: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None
    steps: list[QaRunStepResponse] = Field(default_factory=list)


class QaAdminRunSummaryResponse(CamelModel):
    """Thông tin tóm tắt run dành cho màn hình quản trị."""

    run_code: str
    conversation_id: Optional[str] = None
    user_id: Optional[str] = None
    user_email: Optional[str] = None
    user_username: Optional[str] = None
    user_full_name: Optional[str] = None
    assistant_message_id: Optional[str] = None
    mode: Literal["content", "scenario"]
    status: str
    latency_ms: Optional[float] = None
    input_preview: str
    error_message: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None


class QaDailyRunCount(CamelModel):
    """Số lượng run QA theo ngày cho biểu đồ xu hướng."""

    date: str
    total: int
    success: int
    failed: int


class QaDailyFeedbackCount(CamelModel):
    """Số lượng feedback theo ngày cho biểu đồ xu hướng."""

    date: str
    up: int
    down: int


class QaAdminStatsResponse(CamelModel):
    """Thống kê run và feedback QA dành cho dashboard quản trị."""

    total_runs: int
    success_runs: int
    failed_runs: int
    running_runs: int
    content_runs: int
    scenario_runs: int
    avg_latency_ms: Optional[float] = None
    runs_with_verification: int
    runs_with_missing_facts: int
    feedback_total: int = 0
    feedback_up: int = 0
    feedback_down: int = 0
    feedback_by_reason: dict[str, int] = Field(default_factory=dict)
    daily_runs: list[QaDailyRunCount] = Field(default_factory=list)
    daily_feedback: list[QaDailyFeedbackCount] = Field(default_factory=list)
    trend_days: int = 7


class QaSyncRequest(CamelModel):
    """Body request cho endpoint QA sync V2."""

    input: str = Field(
        ..., min_length=1, max_length=5000, description="Câu hỏi người dùng"
    )
    mode: Literal["content", "scenario"] = Field(default="content")
    conversation_id: Optional[str] = None


class QaStreamRequest(CamelModel):
    """Body request cho endpoint QA stream V2."""

    input: str = Field(
        ..., min_length=1, max_length=5000, description="Câu hỏi người dùng"
    )
    mode: Literal["content", "scenario"] = Field(default="content")


class QaConversationCreateRequest(CamelModel):
    """Body request cho endpoint tạo hội thoại QA."""

    title: Optional[str] = Field(
        default=None,
        description="Tiêu đề hội thoại, mặc định 'Cuộc trò chuyện mới'",
    )
    mode: Literal["content", "scenario"] = Field(default="content")

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: Optional[str]) -> Optional[str]:
        """Chuẩn hóa và kiểm tra tiêu đề hội thoại.

        Args:
            value: Tiêu đề đầu vào.

        Returns:
            Optional[str]: Tiêu đề đã trim hoặc None.

        Raises:
            ValueError: Khi tiêu đề rỗng hoặc vượt quá 255 ký tự.
        """
        if value is None:
            return value
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("title không được để trống")
        if len(trimmed) > 255:
            raise ValueError("title không được vượt quá 255 ký tự")
        return trimmed


class QaConversationUpdateRequest(CamelModel):
    """Body request cho endpoint đổi tên hội thoại QA."""

    title: str = Field(..., description="Tiêu đề hội thoại")

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        """Chuẩn hóa và kiểm tra tiêu đề hội thoại.

        Args:
            value: Tiêu đề đầu vào.

        Returns:
            str: Tiêu đề đã trim.

        Raises:
            ValueError: Khi tiêu đề rỗng hoặc vượt quá 255 ký tự.
        """
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("title không được để trống")
        if len(trimmed) > 255:
            raise ValueError("title không được vượt quá 255 ký tự")
        return trimmed


class QaSyncResult(CamelModel):
    """Kết quả sync QA theo contract V2."""

    conversation_id: str
    user_message_id: str
    assistant_message_id: str
    run_id: str
    run_code: str
    mode: Literal["content", "scenario"]
    answer: str
    relevant_laws: list[RagCitation] = Field(default_factory=list)
    citations: list[RagCitation] = Field(default_factory=list)
    relevant_documents: list[RelevantDocument] = Field(default_factory=list)
    usage: RagUsage


# =====================
# V2 QA SSE payload models
# =====================


class QaStreamMetaData(CamelModel):
    """Payload SSE event `meta`."""

    mode: Optional[str] = None


class QaStreamDeltaData(CamelModel):
    """Payload SSE event `delta`."""

    text: str = ""


class QaStreamDoneData(CamelModel):
    """Payload SSE event `done`."""

    answer: str = ""
    citations: list[RagCitation] = Field(default_factory=list)
    relevant_laws: list[RagCitation] = Field(default_factory=list)
    relevant_documents: list[RelevantDocument] = Field(default_factory=list)
    usage: RagUsage = Field(default_factory=lambda: RagUsage(latency_ms=0.0))


class QaStreamErrorData(CamelModel):
    """Payload SSE event `error`."""

    error_code: str = "INTERNAL_ERROR"
    message: str = "Không thể xử lý yêu cầu lúc này."
    run_id: Optional[str] = None


class QaStreamRetrievalStepData(CamelModel):
    """Payload data cho step `retrieval`."""

    relevant_laws: list[RagCitation] = Field(default_factory=list)
    relevant_documents: list[RelevantDocument] = Field(default_factory=list)


class QaStreamRuleRetrievalStepData(CamelModel):
    """Payload data cho step `rule_retrieval`."""

    relevant_law_count: int = 0
    article_count: int = 0
    rule_count: int = 0
    rule_ids: list[str] = Field(default_factory=list)
    pending_rule_ids: list[Optional[str]] = Field(default_factory=list)
    truncated: bool = False


class QaStreamFactExtractionStepData(CamelModel):
    """Payload data cho step `fact_extraction`."""

    rule_ids: list[Optional[str]] = Field(default_factory=list)
    predicate_count: Optional[int] = None
    facts: dict[str, Any] = Field(default_factory=dict)
    missing_facts: list[Any] = Field(default_factory=list)
    evidence_count: Optional[int] = None
    error_code: Optional[str] = None
    message: Optional[str] = None


class QaStreamVerificationStepData(CamelModel):
    """Payload data cho step `verification`."""

    total_rules: Optional[int] = None
    evaluated_rules: Optional[int] = None
    pending_review_rules: Optional[int] = None
    applicability: dict[str, int] = Field(default_factory=dict)
    compliance: dict[str, int] = Field(default_factory=dict)


class QaStreamGenerationStepData(CamelModel):
    """Payload data cho step `generation` (reserved)."""

    answer: Optional[str] = None
    citations: list[RagCitation] = Field(default_factory=list)
    citation_count: Optional[int] = None


_QA_STEP_DATA_MODELS: dict[str, type[CamelModel]] = {
    "retrieval": QaStreamRetrievalStepData,
    "rule_retrieval": QaStreamRuleRetrievalStepData,
    "fact_extraction": QaStreamFactExtractionStepData,
    "verification": QaStreamVerificationStepData,
    "generation": QaStreamGenerationStepData,
}


class QaStreamStepEvent(CamelModel):
    """Payload SSE event `step`."""

    step: str
    status: Optional[str] = None
    data: dict[str, Any] = Field(default_factory=dict)


def serialize_qa_stream_event(event: str, data: dict[str, Any]) -> dict[str, Any]:
    """Serialize payload SSE QA sang camelCase bằng Pydantic model.

    Args:
        event: Tên event SSE.
        data: Payload nội bộ (snake_case).

    Returns:
        dict[str, Any]: Payload camelCase, giữ sparse field theo dữ liệu thực tế.
    """
    if event == "meta":
        model = QaStreamMetaData.model_validate(data)
        return model.model_dump(by_alias=True, exclude_unset=True)
    if event == "delta":
        model = QaStreamDeltaData.model_validate(data)
        return model.model_dump(by_alias=True, exclude_unset=True)
    if event == "done":
        model = QaStreamDoneData.model_validate(data)
        return model.model_dump(by_alias=True, exclude_unset=True)
    if event == "error":
        model = QaStreamErrorData.model_validate(data)
        return model.model_dump(by_alias=True)
    if event == "step":
        step_name = str(data.get("step", ""))
        step_payload = data.get("data") or {}
        model_cls = _QA_STEP_DATA_MODELS.get(step_name)
        if model_cls is not None:
            step_payload = model_cls.model_validate(step_payload).model_dump(
                by_alias=True, exclude_unset=True
            )
        envelope_data: dict[str, Any] = {
            "step": step_name,
            "data": step_payload,
        }
        if "status" in data:
            envelope_data["status"] = data.get("status")
        envelope = QaStreamStepEvent.model_validate(envelope_data)
        return envelope.model_dump(by_alias=True, exclude_unset=True)
    return data
