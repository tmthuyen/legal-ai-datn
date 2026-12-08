"""Hậu xử lý kết quả sinh QA từ LLM.

Module này kiểm tra citation, map candidate sang citation_id cuối và dựng QA row
đúng schema contract.
"""

from src.common.custom_exception import CustomException
from src.generation.citation_utils import (
    extract_citation_ids,
    normalize_citation_syntax,
    rewrite_citations,
    validate_citation_syntax,
)
from src.generation.models import (
    CandidateProvision,
    GeneratedQAItem,
    QAItem,
    RelevantDocument,
    RelevantLaw,
)


def build_qa_row(
    item: GeneratedQAItem,
    candidates: list[CandidateProvision],
    article: dict[str, object],
    qa_type: str,
    qa_id: str,
) -> QAItem:
    """Dựng QA row hoàn chỉnh từ output LLM.

    Args:
        item: QA item thô do LLM sinh ra.
        candidates: Danh sách candidate provisions của Article.
        article: Metadata article catalog.
        qa_type: Loại QA.
        qa_id: ID QA cuối.

    Returns:
        QAItem: QA row đúng schema.

    Raises:
        CustomException: Khi citation hoặc dữ liệu bắt buộc không hợp lệ.
    """
    answer_text = normalize_citation_syntax(answer=item.answer.strip())
    question_text = item.question.strip()
    if not question_text:
        raise CustomException(
            message="Question rỗng sau khi sinh.",
            status_code=400,
            error_code="EMPTY_QUESTION",
        )
    if not answer_text:
        raise CustomException(
            message="Answer rỗng sau khi sinh.",
            status_code=400,
            error_code="EMPTY_ANSWER",
        )

    syntax_errors = validate_citation_syntax(answer=answer_text)
    if syntax_errors:
        raise CustomException(
            message="; ".join(syntax_errors),
            status_code=400,
            error_code="INVALID_CITATION_SYNTAX",
        )

    cited_candidate_ids = extract_citation_ids(answer=answer_text)
    if not cited_candidate_ids:
        raise CustomException(
            message="Answer không có inline citation [n].",
            status_code=400,
            error_code="MISSING_CITATIONS",
        )

    candidate_map = {candidate.candidate_id: candidate for candidate in candidates}
    _validate_candidate_ids(
        cited_candidate_ids=cited_candidate_ids,
        candidate_map=candidate_map,
    )
    _validate_used_candidate_ids(
        used_candidate_ids=item.used_candidate_ids,
        cited_candidate_ids=cited_candidate_ids,
    )
    _validate_unique_node_ids(
        cited_candidate_ids=cited_candidate_ids,
        candidate_map=candidate_map,
    )

    final_answer, relevant_laws = _map_citations(
        answer_text=answer_text,
        cited_candidate_ids=cited_candidate_ids,
        candidate_map=candidate_map,
    )
    relevant_documents = _build_relevant_documents(relevant_laws=relevant_laws)

    return QAItem(
        id=qa_id,
        qa_type=qa_type,
        category=str(article.get("category", "Dân sự")),
        source="synthetic",
        question=question_text,
        answer=final_answer,
        relevant_documents=relevant_documents,
        relevant_laws=relevant_laws,
        url=None,
        title=None,
        collected_at_utc=None,
        raw_answer=None,
    )


def _validate_candidate_ids(
    cited_candidate_ids: list[int],
    candidate_map: dict[int, CandidateProvision],
) -> None:
    """Kiểm tra candidate IDs được cite có tồn tại.

    Args:
        cited_candidate_ids: Danh sách candidate ID được cite.
        candidate_map: Mapping candidate_id -> candidate.

    Raises:
        CustomException: Khi có candidate ID không tồn tại.
    """
    invalid_ids = [
        candidate_id
        for candidate_id in cited_candidate_ids
        if candidate_id not in candidate_map
    ]
    if invalid_ids:
        raise CustomException(
            message=f"Answer cite candidate_id không hợp lệ: {invalid_ids}",
            status_code=400,
            error_code="INVALID_CITATION_ID",
        )


def _validate_used_candidate_ids(
    used_candidate_ids: list[int],
    cited_candidate_ids: list[int],
) -> None:
    """Kiểm tra used_candidate_ids khớp đúng tập citation trong answer.

    Args:
        used_candidate_ids: Danh sách ID LLM khai báo.
        cited_candidate_ids: Danh sách ID thực tế xuất hiện trong answer.

    Raises:
        CustomException: Khi có ID trùng, thiếu hoặc thừa.
    """
    if len(used_candidate_ids) != len(set(used_candidate_ids)):
        raise CustomException(
            message=f"used_candidate_ids bị trùng: {used_candidate_ids}",
            status_code=400,
            error_code="DUPLICATE_USED_CANDIDATE_IDS",
        )
    if set(used_candidate_ids) != set(cited_candidate_ids):
        raise CustomException(
            message=(
                "used_candidate_ids không khớp citation trong answer: "
                f"{sorted(set(used_candidate_ids))} != {sorted(set(cited_candidate_ids))}"
            ),
            status_code=400,
            error_code="USED_CANDIDATE_MISMATCH",
        )


def _validate_unique_node_ids(
    cited_candidate_ids: list[int],
    candidate_map: dict[int, CandidateProvision],
) -> None:
    """Kiểm tra mỗi node_id chỉ được cite một lần.

    Args:
        cited_candidate_ids: Danh sách candidate ID được cite.
        candidate_map: Mapping candidate_id -> candidate.

    Raises:
        CustomException: Khi một node_id xuất hiện qua nhiều candidate ID.
    """
    node_ids = [
        candidate_map[candidate_id].node_id for candidate_id in cited_candidate_ids
    ]
    if len(node_ids) != len(set(node_ids)):
        raise CustomException(
            message=f"Answer cite trùng node_id: {node_ids}",
            status_code=400,
            error_code="DUPLICATE_NODE_CITATION",
        )


def _map_citations(
    answer_text: str,
    cited_candidate_ids: list[int],
    candidate_map: dict[int, CandidateProvision],
) -> tuple[str, list[RelevantLaw]]:
    """Map candidate IDs sang citation IDs cuối và rewrite answer.

    Args:
        answer_text: Nội dung answer gốc.
        cited_candidate_ids: Candidate IDs theo thứ tự xuất hiện.
        candidate_map: Mapping candidate_id -> candidate.

    Returns:
        tuple[str, list[RelevantLaw]]: Answer đã rewrite và danh sách relevant laws.
    """
    id_map = {
        candidate_id: index + 1
        for index, candidate_id in enumerate(cited_candidate_ids)
    }
    rewritten_answer = rewrite_citations(answer=answer_text, id_map=id_map)

    relevant_laws: list[RelevantLaw] = []
    for candidate_id in cited_candidate_ids:
        candidate = candidate_map[candidate_id]
        relevant_laws.append(
            RelevantLaw(
                citation_id=id_map[candidate_id],
                document_id=candidate.document_id,
                document_name=candidate.document_name,
                node_id=candidate.node_id,
                citation=candidate.citation,
                hierarchy=candidate.hierarchy,
                content=candidate.content,
            )
        )
    return rewritten_answer, relevant_laws


def _build_relevant_documents(
    relevant_laws: list[RelevantLaw],
) -> list[RelevantDocument]:
    """Tạo danh sách relevant documents từ relevant laws.

    Args:
        relevant_laws: Danh sách relevant laws.

    Returns:
        list[RelevantDocument]: Danh sách document đã dedupe.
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
