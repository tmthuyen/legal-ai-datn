"""Mô hình dữ liệu cho pipeline sinh synthetic legal QA.

Module này định nghĩa các schema dùng trong quá trình sinh, hậu xử lý,
validate và lưu dataset QA theo contract.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class RelevantDocument(BaseModel):
    """Thông tin văn bản pháp luật được trích dẫn trong QA."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    document_name: str


class LegalHierarchy(BaseModel):
    """Phân cấp pháp lý của một căn cứ được trích dẫn."""

    model_config = ConfigDict(extra="forbid")

    article: Optional[str] = None
    clause: Optional[str] = None
    point: Optional[str] = None
    section: Optional[str] = None
    subsection: Optional[str] = None
    part: Optional[str] = None
    chapter: Optional[str] = None


class RelevantLaw(BaseModel):
    """Một căn cứ pháp luật được dùng trong câu trả lời."""

    model_config = ConfigDict(extra="forbid")

    citation_id: int
    document_id: str
    document_name: str
    node_id: str
    citation: str
    hierarchy: LegalHierarchy
    content: str


class QAItem(BaseModel):
    """Một mẫu QA theo schema dataset synthetic."""

    model_config = ConfigDict(extra="forbid")

    id: str
    qa_type: Literal["content", "scenario"]
    category: str
    source: str
    question: str
    answer: str
    relevant_documents: list[RelevantDocument]
    relevant_laws: list[RelevantLaw]
    url: Optional[str] = None
    title: Optional[str] = None
    collected_at_utc: Optional[str] = None
    raw_answer: Optional[str] = None


class CandidateProvision(BaseModel):
    """Một provision ứng viên được đưa vào prompt cho LLM."""

    model_config = ConfigDict(extra="forbid")

    candidate_id: int
    document_id: str
    document_name: str
    node_id: str
    citation: str
    level: Literal["article", "clause", "point"]
    hierarchy: LegalHierarchy
    content: str
    context: Optional[str] = None


class ApplicableProvision(BaseModel):
    """Một Điều/Khoản/Điểm thực sự được áp dụng trong câu trả lời."""

    model_config = ConfigDict(extra="forbid")

    candidate_id: int
    reason: str = ""


class GeneratedQAItem(BaseModel):
    """Một QA item thô do LLM sinh ra trước khi hậu xử lý."""

    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str
    applicable_provisions: list[ApplicableProvision] = Field(default_factory=list)
    unresolved_facts: list[str] = Field(default_factory=list)
    used_candidate_ids: list[int] = Field(default_factory=list)


class GenerationResponse(BaseModel):
    """Phản hồi JSON mong đợi từ LLM."""

    model_config = ConfigDict(extra="forbid")

    items: list[GeneratedQAItem] = Field(default_factory=list)


class ManifestCounts(BaseModel):
    """Thống kê số lượng QA trong manifest."""

    model_config = ConfigDict(extra="forbid")

    content: int = 0
    scenario: int = 0
    total: int = 0


class ManifestSplit(BaseModel):
    """Thông tin split theo Article."""

    model_config = ConfigDict(extra="forbid")

    train_articles: list[str] = Field(default_factory=list)
    val_articles: list[str] = Field(default_factory=list)
    test_articles: list[str] = Field(default_factory=list)


class ManifestGenerator(BaseModel):
    """Thông tin cấu hình generator trong manifest."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str
    prompt_version: str = "v1"


class ManifestFiles(BaseModel):
    """Tên file output trong manifest."""

    model_config = ConfigDict(extra="forbid")

    content_qa: str = "content_qa.jsonl"
    scenario_qa: str = "scenario_qa.jsonl"


class DatasetManifest(BaseModel):
    """Manifest mô tả dataset synthetic QA đã sinh."""

    model_config = ConfigDict(extra="forbid")

    dataset_name: str = "Vietnamese Legal QA"
    version: str = "1.0"
    language: str = "vi"
    schema_version: str = "1.0"
    qa_types: list[str] = Field(default_factory=lambda: ["content", "scenario"])
    files: ManifestFiles = Field(default_factory=ManifestFiles)
    citation_format: str = "[n]"
    reasoning_mode: str = "natural_language"
    source_rules: str
    source_version: Optional[str] = None
    generator: ManifestGenerator
    counts: ManifestCounts = Field(default_factory=ManifestCounts)
    split: ManifestSplit = Field(default_factory=ManifestSplit)


class JudgeResult(BaseModel):
    """Kết quả đánh giá một QA row bởi LLM judge."""

    model_config = ConfigDict(extra="forbid")

    qa_type_correct: bool = False
    question_answerable: bool = False
    answer_correct: bool = False
    answer_complete: bool = False
    legal_grounding: bool = False
    citations_support_claims: bool = False
    restates_legal_content: bool = False
    exceptions_handled: bool = False
    unsupported_legal_claims: list[str] = Field(default_factory=list)
    unsupported_scenario_details: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    verdict: Literal["PASS", "FAIL"] = "FAIL"
