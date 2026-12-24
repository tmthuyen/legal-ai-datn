"""Mô hình dữ liệu cho pipeline sinh QA thường V2.

Module này định nghĩa enum, schema output LLM, QA row cuối cùng và các model
manifest/checkpoint theo contract ``GENERATED_QA_V2``.
"""

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.generation.models import RelevantDocument, RelevantLaw

REFUSAL_ANSWER = "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."


class VariantType(str, Enum):
    """Loại biến thể tình huống trong QA V2."""

    DU_DIEU_KIEN = "DU_DIEU_KIEN"
    PHAN_THUC = "PHAN_THUC"
    TINH_TIET_DU = "TINH_TIET_DU"
    NGOAI_LE_TRONG_DIEU = "NGOAI_LE_TRONG_DIEU"
    NGOAI_LE_DIEU_KHAC = "NGOAI_LE_DIEU_KHAC"
    THAM_CHIEU = "THAM_CHIEU"
    THIEU_DU_KIEN = "THIEU_DU_KIEN"
    KHONG_CO_CAN_CU = "KHONG_CO_CAN_CU"


class ReasoningType(str, Enum):
    """Mức suy luận của QA V2."""

    ONE_HOP = "1_hop"
    MULTI_HOP = "multi_hop"
    NO_BASIS_REFUSAL = "no_basis_refusal"


class ItemStatus(str, Enum):
    """Trạng thái validator của một QA row."""

    OK = "ok"
    WARNING = "warning"
    FAILED = "failed"


class StatusReasonLevel(str, Enum):
    """Mức độ của một lý do status."""

    WARNING = "warning"
    FAILED = "failed"


class CheckpointStatus(str, Enum):
    """Trạng thái xử lý của một Article trong checkpoint."""

    PENDING = "pending"
    RUNNING = "running"
    OK = "ok"
    WARNING = "warning"
    FAILED = "failed"


class StatusReason(BaseModel):
    """Một lý do gán warning/failed cho row, group hoặc Article."""

    model_config = ConfigDict(extra="forbid")

    level: StatusReasonLevel
    code: str
    message: str


class RawQAItemV2(BaseModel):
    """Một item thô do LLM sinh ra trước khi hậu xử lý."""

    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str
    variant_type: VariantType
    reasoning_type: ReasoningType
    scenario_group_id: str
    used_candidate_ids: list[int] = Field(default_factory=list)
    unresolved_facts: list[str] = Field(default_factory=list)


class RawGenerationResponse(BaseModel):
    """Phản hồi JSON mong đợi từ LLM cho một Article."""

    model_config = ConfigDict(extra="forbid")

    items: list[object] = Field(default_factory=list)


class QAItemV2(BaseModel):
    """Một mẫu QA scenario V2 hoàn chỉnh theo contract."""

    model_config = ConfigDict(extra="forbid")

    id: str
    qa_type: Literal["scenario"]
    article_id: str
    category: str
    source: str
    variant_type: VariantType
    reasoning_type: ReasoningType
    scenario_group_id: str
    question: str
    answer: str
    unresolved_facts: list[str]
    status: ItemStatus = ItemStatus.OK
    status_reasons: list[StatusReason] = Field(default_factory=list)
    attempt: int = 1
    relevant_documents: list[RelevantDocument]
    relevant_laws: list[RelevantLaw]
    url: Optional[str] = None
    title: Optional[str] = None
    collected_at_utc: Optional[str] = None
    raw_answer: Optional[str] = None


class ArticleCheckpoint(BaseModel):
    """Trạng thái checkpoint của một Article."""

    model_config = ConfigDict(extra="forbid")

    status: CheckpointStatus = CheckpointStatus.PENDING
    retry_count: int = 0
    attempt: int = 0
    raw_response_path: Optional[str] = None
    last_error: Optional[str] = None
    generated_items: int = 0
    status_counts: dict[str, int] = Field(default_factory=dict)
    group_status: dict[str, str] = Field(default_factory=dict)


class CheckpointDocument(BaseModel):
    """Toàn bộ dữ liệu checkpoint của một lần sinh."""

    model_config = ConfigDict(extra="forbid")

    contract: str = "GENERATED_QA_V2"
    schema_version: str = "2.1"
    context_file: str
    articles: dict[str, ArticleCheckpoint] = Field(default_factory=dict)


class ManifestGenerator(BaseModel):
    """Thông tin generator được ghi trong manifest."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str


class ManifestCountsV2(BaseModel):
    """Thống kê số lượng QA V2 trong manifest."""

    model_config = ConfigDict(extra="forbid")

    total: int = 0
    articles: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    by_variant_type: dict[str, int] = Field(default_factory=dict)
    by_reasoning_type: dict[str, int] = Field(default_factory=dict)


class ManifestResume(BaseModel):
    """Thống kê resume của một lần chạy."""

    model_config = ConfigDict(extra="forbid")

    skipped_ok: int = 0
    skipped_warning: int = 0
    processed: int = 0
    failed_articles: int = 0


class DatasetManifestV2(BaseModel):
    """Manifest mô tả dataset QA V2 đã sinh."""

    model_config = ConfigDict(extra="forbid")

    contract: str = "GENERATED_QA_V2"
    schema_version: str = "2.1"
    qa_type: str = "scenario"
    prompt_version: str = "qa_v2.1"
    context_file: str
    generated_at: str
    generator: ManifestGenerator
    counts: ManifestCountsV2 = Field(default_factory=ManifestCountsV2)
    resume: ManifestResume = Field(default_factory=ManifestResume)
