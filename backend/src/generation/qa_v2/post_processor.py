"""Hậu xử lý output LLM thành QA row V2.

Module này dựng row kể cả khi item có lỗi semantic/citation (no-drop), giữ
nguyên candidate_id làm citation_id, gắn thêm provision nhiễu và dựng
``relevant_laws`` từ context.
"""

from typing import Optional

from src.generation.citation_utils import (
    extract_citation_ids,
    normalize_citation_syntax,
    validate_citation_syntax,
)
from src.generation.models import (
    CandidateProvision,
    RelevantDocument,
    RelevantLaw,
)
from src.generation.qa_v2.models import (
    REFUSAL_ANSWER,
    ItemStatus,
    QAItemV2,
    RawQAItemV2,
    ReasoningType,
    StatusReason,
    StatusReasonLevel,
    VariantType,
)
from src.generation.seed_catalog import get_document_category

_MAX_DISTRACTOR_LAWS = 2


def post_process_item(
    raw_item: RawQAItemV2,
    candidates: list[CandidateProvision],
    article: dict[str, object],
    qa_id: str,
    attempt: int = 1,
    supporting_context: Optional[list[dict[str, object]]] = None,
) -> QAItemV2:
    """Dựng QA row V2 hoàn chỉnh từ một item LLM.

    Args:
        raw_item: Item thô đã qua schema tối thiểu.
        candidates: Danh sách candidate provisions của Article.
        article: Article gốc trong context.
        qa_id: ID QA dự kiến.
        attempt: Lần gọi LLM sinh ra item.
        supporting_context: Context ngoại lệ/dẫn chiếu của Article.

    Returns:
        QAItemV2: QA row hoàn chỉnh, kể cả khi có lỗi semantic/citation.
    """
    question_text = raw_item.question.strip()
    answer_text = raw_item.answer.strip()
    scenario_group_id = raw_item.scenario_group_id.strip()
    failures: list[StatusReason] = []

    def add_failure(code: str, message: str) -> None:
        """Ghi một lý do failed vào danh sách của row.

        Args:
            code: Mã lỗi ổn định.
            message: Mô tả lỗi.
        """
        failures.append(
            StatusReason(
                level=StatusReasonLevel.FAILED,
                code=code,
                message=message,
            )
        )

    if not question_text:
        add_failure("EMPTY_QUESTION", "Question rỗng sau khi sinh.")
    if not answer_text:
        add_failure("EMPTY_ANSWER", "Answer rỗng sau khi sinh.")
    if not scenario_group_id:
        add_failure("EMPTY_SCENARIO_GROUP_ID", "scenario_group_id rỗng.")

    normalized_answer = normalize_citation_syntax(answer=answer_text)
    unresolved_facts = [
        fact.strip() for fact in raw_item.unresolved_facts if fact.strip()
    ]
    relevant_laws: list[RelevantLaw] = []
    relevant_documents: list[RelevantDocument] = []

    if raw_item.variant_type == VariantType.KHONG_CO_CAN_CU:
        _collect_refusal_failures(
            raw_item=raw_item,
            answer=normalized_answer,
            add_failure=add_failure,
        )
        relevant_laws = _build_context_laws(
            candidates=candidates,
            supporting_context=supporting_context,
        )
        relevant_documents = _build_relevant_documents(relevant_laws=relevant_laws)
    else:
        _collect_non_refusal_failures(
            raw_item=raw_item,
            answer=normalized_answer,
            add_failure=add_failure,
        )
        syntax_errors = validate_citation_syntax(answer=normalized_answer)
        if syntax_errors:
            add_failure("INVALID_CITATION_SYNTAX", "; ".join(syntax_errors))
        cited_candidate_ids = extract_citation_ids(answer=normalized_answer)
        if not cited_candidate_ids:
            add_failure(
                "MISSING_CITATIONS",
                "Answer không có inline citation [candidate_id].",
            )
        candidate_map = {candidate.candidate_id: candidate for candidate in candidates}
        valid_cited_ids = [
            candidate_id
            for candidate_id in cited_candidate_ids
            if candidate_id in candidate_map
        ]
        invalid_ids = [
            candidate_id
            for candidate_id in cited_candidate_ids
            if candidate_id not in candidate_map
        ]
        if invalid_ids:
            add_failure(
                "INVALID_CITATION_ID",
                f"Answer cite candidate_id không hợp lệ: {invalid_ids}",
            )
        if len(raw_item.used_candidate_ids) != len(set(raw_item.used_candidate_ids)):
            add_failure(
                "DUPLICATE_USED_CANDIDATE_IDS",
                f"used_candidate_ids bị trùng: {raw_item.used_candidate_ids}",
            )
        if set(raw_item.used_candidate_ids) != set(cited_candidate_ids):
            add_failure(
                "USED_CANDIDATE_MISMATCH",
                "used_candidate_ids không khớp citation trong answer: "
                f"{sorted(set(raw_item.used_candidate_ids))} != "
                f"{sorted(set(cited_candidate_ids))}",
            )
        if valid_cited_ids:
            normalized_answer, relevant_laws = _map_citations(
                answer_text=normalized_answer,
                cited_candidate_ids=valid_cited_ids,
                candidate_map=candidate_map,
            )
            used_candidate_ids = set(valid_cited_ids)
            relevant_laws.extend(
                _build_distractor_laws(
                    candidates=candidates,
                    used_candidate_ids=used_candidate_ids,
                    existing_laws=relevant_laws,
                    supporting_context=supporting_context,
                )
            )
            relevant_laws.sort(key=lambda law: law.citation_id)
        relevant_documents = _build_relevant_documents(relevant_laws=relevant_laws)

    article_id = str(article.get("article_id", "")).strip()
    document_id = str(article.get("document_id", "")).strip()
    category = str(
        article.get("category") or get_document_category(document_id=document_id)
    )
    status = ItemStatus.FAILED if failures else ItemStatus.OK
    return QAItemV2(
        id=qa_id,
        qa_type="scenario",
        article_id=article_id,
        category=category,
        source="synthetic",
        variant_type=raw_item.variant_type,
        reasoning_type=raw_item.reasoning_type,
        scenario_group_id=scenario_group_id,
        question=question_text,
        answer=normalized_answer,
        unresolved_facts=unresolved_facts,
        status=status,
        status_reasons=failures,
        attempt=attempt,
        relevant_documents=relevant_documents,
        relevant_laws=relevant_laws,
        url=None,
        title=None,
        collected_at_utc=None,
        raw_answer=None,
    )


def _collect_refusal_failures(
    raw_item: RawQAItemV2,
    answer: str,
    add_failure,
) -> None:
    """Thu thập lỗi của item KHONG_CO_CAN_CU.

    Args:
        raw_item: Item thô từ LLM.
        answer: Answer sau chuẩn hóa citation.
        add_failure: Hàm ghi lỗi vào row.
    """
    if raw_item.reasoning_type != ReasoningType.NO_BASIS_REFUSAL:
        add_failure(
            "INVALID_REFUSAL_REASONING_TYPE",
            "KHONG_CO_CAN_CU phải dùng reasoning_type=no_basis_refusal.",
        )
    if raw_item.used_candidate_ids:
        add_failure(
            "INVALID_REFUSAL_USED_IDS",
            "KHONG_CO_CAN_CU phải có used_candidate_ids=[].",
        )
    if extract_citation_ids(answer=answer):
        add_failure(
            "REFUSAL_HAS_CITATION",
            "KHONG_CO_CAN_CU không được có marker citation trong answer.",
        )
    if answer != REFUSAL_ANSWER:
        add_failure(
            "INVALID_REFUSAL_ANSWER",
            "KHONG_CO_CAN_CU phải trả lời đúng duy nhất câu refusal.",
        )


def _collect_non_refusal_failures(
    raw_item: RawQAItemV2,
    answer: str,
    add_failure,
) -> None:
    """Thu thập lỗi variant/reasoning của item có citation.

    Args:
        raw_item: Item thô từ LLM.
        answer: Answer sau chuẩn hóa citation.
        add_failure: Hàm ghi lỗi vào row.
    """
    if raw_item.reasoning_type == ReasoningType.NO_BASIS_REFUSAL:
        add_failure(
            "INVALID_REASONING_TYPE",
            "Chỉ KHONG_CO_CAN_CU được dùng no_basis_refusal.",
        )
    if (
        raw_item.variant_type == VariantType.NGOAI_LE_DIEU_KHAC
        and raw_item.reasoning_type != ReasoningType.MULTI_HOP
    ):
        add_failure(
            "INVALID_EXCEPTION_REASONING_TYPE",
            "NGOAI_LE_DIEU_KHAC bắt buộc reasoning_type=multi_hop.",
        )


def _map_citations(
    answer_text: str,
    cited_candidate_ids: list[int],
    candidate_map: dict[int, CandidateProvision],
) -> tuple[str, list[RelevantLaw]]:
    """Dựng relevant_laws từ candidate_id, giữ nguyên marker trong answer.

    Args:
        answer_text: Answer gốc đã chuẩn hóa cú pháp marker.
        cited_candidate_ids: Candidate ID xuất hiện trong answer.
        candidate_map: Mapping candidate_id -> candidate.

    Returns:
        tuple[str, list[RelevantLaw]]: Answer giữ nguyên và danh sách luật.
    """
    relevant_laws: list[RelevantLaw] = []
    for candidate_id in cited_candidate_ids:
        candidate = candidate_map[candidate_id]
        relevant_laws.append(_to_relevant_law(candidate=candidate))
    return answer_text, relevant_laws


def _to_relevant_law(candidate: CandidateProvision) -> RelevantLaw:
    """Chuyển candidate provision thành RelevantLaw giữ nguyên candidate_id.

    Args:
        candidate: Candidate provision từ context.

    Returns:
        RelevantLaw: Law với citation_id bằng candidate_id.
    """
    return RelevantLaw(
        citation_id=candidate.candidate_id,
        document_id=candidate.document_id,
        document_name=candidate.document_name,
        node_id=candidate.node_id,
        citation=candidate.citation,
        hierarchy=candidate.hierarchy,
        content=candidate.content,
    )


def _build_context_laws(
    candidates: list[CandidateProvision],
    supporting_context: Optional[list[dict[str, object]]] = None,
) -> list[RelevantLaw]:
    """Dựng tối đa 2 law metadata từ context cho row KHONG_CO_CAN_CU.

    Args:
        candidates: Danh sách candidate provisions của Article.
        supporting_context: Context ngoại lệ/dẫn chiếu của Article.

    Returns:
        list[RelevantLaw]: Danh sách law metadata sort theo candidate_id.
    """
    return _build_distractor_laws(
        candidates=candidates,
        used_candidate_ids=set(),
        existing_laws=[],
        supporting_context=supporting_context,
    )


def _build_distractor_laws(
    candidates: list[CandidateProvision],
    used_candidate_ids: set[int],
    existing_laws: list[RelevantLaw],
    supporting_context: Optional[list[dict[str, object]]] = None,
) -> list[RelevantLaw]:
    """Chọn tối đa 2 provision nhiễu theo thứ tự nguồn ưu tiên.

    Args:
        candidates: Danh sách candidate của Article.
        used_candidate_ids: Candidate ID đã được cite trong answer.
        existing_laws: Các law đã dựng từ provision được cite.
        supporting_context: Context ngoại lệ/dẫn chiếu của Article.

    Returns:
        list[RelevantLaw]: Danh sách law nhiễu sort theo citation_id.
    """
    candidate_map = {candidate.candidate_id: candidate for candidate in candidates}
    existing_nodes = {law.node_id for law in existing_laws}
    ordered_candidates = _ordered_distractor_candidates(
        candidates=candidates,
        candidate_map=candidate_map,
        supporting_context=supporting_context,
    )
    distractors: list[RelevantLaw] = []
    for candidate in ordered_candidates:
        if len(distractors) >= _MAX_DISTRACTOR_LAWS:
            break
        if candidate.candidate_id in used_candidate_ids:
            continue
        if any(
            _is_ancestor_or_descendant(candidate.node_id, node_id)
            for node_id in existing_nodes
        ):
            continue
        existing_nodes.add(candidate.node_id)
        distractors.append(_to_relevant_law(candidate=candidate))
    distractors.sort(key=lambda law: law.citation_id)
    return distractors


def _ordered_distractor_candidates(
    candidates: list[CandidateProvision],
    candidate_map: dict[int, CandidateProvision],
    supporting_context: Optional[list[dict[str, object]]],
) -> list[CandidateProvision]:
    """Tạo thứ tự candidate nhiễu: supporting trước, nội bộ Điều sau.

    Args:
        candidates: Danh sách candidate của Article.
        candidate_map: Mapping candidate_id -> candidate.
        supporting_context: Context ngoại lệ/dẫn chiếu của Article.

    Returns:
        list[CandidateProvision]: Candidate theo thứ tự ưu tiên.
    """
    ordered: list[CandidateProvision] = []
    seen: set[int] = set()
    for candidate_id in _supporting_candidate_ids(
        supporting_context=supporting_context,
        candidate_map=candidate_map,
    ):
        if candidate_id in seen:
            continue
        seen.add(candidate_id)
        ordered.append(candidate_map[candidate_id])
    for candidate in sorted(candidates, key=lambda item: item.candidate_id):
        if candidate.candidate_id in seen:
            continue
        seen.add(candidate.candidate_id)
        ordered.append(candidate)
    return ordered


def _supporting_candidate_ids(
    supporting_context: Optional[list[dict[str, object]]],
    candidate_map: dict[int, CandidateProvision],
) -> list[int]:
    """Lấy candidate_id theo thứ tự từ supporting_context.

    Args:
        supporting_context: Context ngoại lệ/dẫn chiếu của Article.
        candidate_map: Mapping candidate_id -> candidate.

    Returns:
        list[int]: Danh sách candidate_id có trong context.
    """
    if not supporting_context:
        return []
    node_to_candidate_id = {
        candidate.node_id: candidate.candidate_id
        for candidate in candidate_map.values()
    }
    ordered_ids: list[int] = []
    for entry in supporting_context:
        if not isinstance(entry, dict):
            continue
        nodes = entry.get("nodes")
        if not isinstance(nodes, list):
            continue
        for node in nodes:
            if not isinstance(node, dict):
                continue
            candidate_id = node.get("candidate_id")
            if not isinstance(candidate_id, int) or isinstance(candidate_id, bool):
                node_id = node.get("node_id")
                candidate_id = node_to_candidate_id.get(str(node_id))
            if isinstance(candidate_id, int) and candidate_id in candidate_map:
                if candidate_id not in ordered_ids:
                    ordered_ids.append(candidate_id)
    return ordered_ids


def _is_ancestor_or_descendant(node_id: str, other_node_id: str) -> bool:
    """Kiểm tra hai node có quan hệ cha/con theo node_id hay không.

    Args:
        node_id: Node id thứ nhất.
        other_node_id: Node id thứ hai.

    Returns:
        bool: True nếu một node là cha hoặc con của node kia.
    """
    if node_id == other_node_id:
        return True
    return node_id.startswith(f"{other_node_id}_") or other_node_id.startswith(
        f"{node_id}_"
    )


def _build_relevant_documents(
    relevant_laws: list[RelevantLaw],
) -> list[RelevantDocument]:
    """Tạo danh sách relevant_documents đã dedupe.

    Args:
        relevant_laws: Danh sách relevant laws.

    Returns:
        list[RelevantDocument]: Danh sách document duy nhất.
    """
    documents: list[RelevantDocument] = []
    seen: set[str] = set()
    for law in relevant_laws:
        if law.document_id in seen:
            continue
        seen.add(law.document_id)
        documents.append(
            RelevantDocument(
                document_id=law.document_id,
                document_name=law.document_name,
            )
        )
    return documents
