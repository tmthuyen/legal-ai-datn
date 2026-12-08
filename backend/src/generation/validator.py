"""Validate synthetic legal QA dataset.

Module này kiểm tra schema, citation, hierarchy, grounding nội dung và chất lượng
dữ liệu theo contract.
"""

import re
from pathlib import Path
from typing import Optional

from src.common.custom_exception import CustomException
from src.generation.citation_utils import (
    extract_citation_ids,
    validate_citation_syntax,
)
from src.generation.models import CandidateProvision, QAItem
from src.generation.seed_catalog import (
    build_hierarchy_for_node,
    extract_article_id,
    extract_node_content,
    infer_node_level,
)
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(name="qa_validator", filename="qa_validator.log")


def load_qa_rows(input_path: Path) -> list[QAItem]:
    """Đọc QA rows từ file JSONL.

    Args:
        input_path: Đường dẫn file JSONL.

    Returns:
        list[QAItem]: Danh sách QA item.

    Raises:
        CustomException: Khi file không tồn tại.
    """
    if not input_path.exists():
        raise CustomException(
            message=f"Không tìm thấy file QA: {input_path}",
            status_code=404,
            error_code="QA_FILE_NOT_FOUND",
        )
    rows = FileUtil.load_jsonl_file(file_path=input_path)
    items: list[QAItem] = []
    for row in rows:
        if isinstance(row, dict):
            items.append(QAItem.model_validate(row))
    return items


def validate_rows(
    rows: list[QAItem],
    allowed_node_ids: Optional[set[str]] = None,
    nodes_index: Optional[dict[str, dict[str, object]]] = None,
) -> dict[str, list[str]]:
    """Validate danh sách QA rows.

    Args:
        rows: Danh sách QA item.
        allowed_node_ids: Tập node_id được phép cite.
        nodes_index: Index node_id -> node để đối chiếu hierarchy/content.

    Returns:
        dict[str, list[str]]: Mapping qa_id -> danh sách lỗi.
    """
    errors: dict[str, list[str]] = {}
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()

    for row in rows:
        row_errors: list[str] = []
        if row.id in seen_ids:
            row_errors.append("id bị trùng")
        seen_ids.add(row.id)

        normalized_question = _normalize_text(text=row.question)
        if normalized_question in seen_questions:
            row_errors.append("question bị trùng")
        seen_questions.add(normalized_question)

        row_errors.extend(
            validate_citations(row=row, allowed_node_ids=allowed_node_ids)
        )
        if nodes_index is not None:
            row_errors.extend(validate_hierarchy(row=row, nodes_index=nodes_index))
            row_errors.extend(
                validate_content_grounding(row=row, nodes_index=nodes_index)
            )
        row_errors.extend(validate_classification(row=row))
        row_errors.extend(_validate_answer_quality(row=row))

        if row_errors:
            errors[row.id] = row_errors

    return errors


def validate_citations(
    row: QAItem,
    allowed_node_ids: Optional[set[str]] = None,
) -> list[str]:
    """Kiểm tra citation và relevant_laws của một QA row.

    Args:
        row: QA item.
        allowed_node_ids: Tập node_id được phép cite.

    Returns:
        list[str]: Danh sách lỗi.
    """
    errors: list[str] = []
    errors.extend(validate_citation_syntax(answer=row.answer))

    cited_ids = extract_citation_ids(answer=row.answer)
    law_ids = [law.citation_id for law in row.relevant_laws]

    if not cited_ids:
        errors.append("answer không có inline citation")
    if law_ids != sorted(law_ids):
        errors.append("citation_id trong relevant_laws không tăng dần")
    if len(law_ids) != len(set(law_ids)):
        errors.append("citation_id trong relevant_laws bị trùng")
    if law_ids and law_ids != list(range(1, len(law_ids) + 1)):
        errors.append("citation_id phải tuần tự từ 1..n")
    if set(cited_ids) != set(law_ids):
        errors.append("tập citation trong answer không khớp relevant_laws")

    for law in row.relevant_laws:
        if not law.content.strip():
            errors.append(f"relevant_laws {law.node_id} có content rỗng")
        if allowed_node_ids is not None and law.node_id not in allowed_node_ids:
            errors.append(f"node_id ngoài phạm vi cho phép: {law.node_id}")
        if law.document_id and not law.node_id.startswith(law.document_id):
            errors.append(f"node_id không khớp document_id: {law.node_id}")
        if law.hierarchy.article is None:
            errors.append(f"hierarchy.article rỗng: {law.node_id}")

    if not row.relevant_documents:
        errors.append("relevant_documents rỗng")
    doc_ids = {doc.document_id for doc in row.relevant_documents}
    law_doc_ids = {law.document_id for law in row.relevant_laws}
    if doc_ids != law_doc_ids:
        errors.append("relevant_documents không khớp tập document của relevant_laws")

    return errors


def validate_hierarchy(
    row: QAItem,
    nodes_index: dict[str, dict[str, object]],
) -> list[str]:
    """Đối chiếu hierarchy của relevant_laws với metadata nguồn.

    Args:
        row: QA item.
        nodes_index: Index node_id -> node.

    Returns:
        list[str]: Danh sách lỗi.
    """
    errors: list[str] = []
    for law in row.relevant_laws:
        node = nodes_index.get(law.node_id)
        if not isinstance(node, dict):
            errors.append(f"node_id không tồn tại trong nodes.json: {law.node_id}")
            continue
        article_id = extract_article_id(node_id=law.node_id)
        expected = build_hierarchy_for_node(
            node=node,
            article_id=article_id,
            nodes_index=nodes_index,
        )
        if law.hierarchy.model_dump() != expected.model_dump():
            errors.append(f"hierarchy không khớp metadata nguồn: {law.node_id}")
    return errors


def validate_content_grounding(
    row: QAItem,
    nodes_index: dict[str, dict[str, object]],
) -> list[str]:
    """Đối chiếu content của relevant_laws với nguyên văn node nguồn.

    Args:
        row: QA item.
        nodes_index: Index node_id -> node.

    Returns:
        list[str]: Danh sách lỗi.
    """
    errors: list[str] = []
    for law in row.relevant_laws:
        node = nodes_index.get(law.node_id)
        if not isinstance(node, dict):
            continue
        level = infer_node_level(node=node)
        expected_content = extract_node_content(node=node, level=level)
        if law.content != expected_content:
            errors.append(f"content không khớp nguyên văn nguồn: {law.node_id}")
    return errors


def validate_classification(row: QAItem) -> list[str]:
    """Kiểm tra heuristic phân loại content/scenario.

    Args:
        row: QA item.

    Returns:
        list[str]: Danh sách lỗi.
    """
    errors: list[str] = []
    if row.qa_type == "scenario" and not _looks_like_scenario_question(
        question=row.question
    ):
        errors.append("scenario question thiếu tình tiết tình huống")
    if (
        row.qa_type == "content"
        and _looks_like_scenario_question(question=row.question)
        and _is_direct_case_question(question=row.question)
    ):
        errors.append("content question có dấu hiệu yêu cầu áp dụng tình huống cụ thể")
    return errors


def build_allowed_node_ids(candidates: list[CandidateProvision]) -> set[str]:
    """Tạo tập node_id được phép từ candidate provisions.

    Args:
        candidates: Danh sách candidate provisions.

    Returns:
        set[str]: Tập node_id hợp lệ.
    """
    return {candidate.node_id for candidate in candidates}


def build_report(errors: dict[str, list[str]], total_rows: int) -> dict[str, object]:
    """Tạo báo cáo validate.

    Args:
        errors: Mapping qa_id -> lỗi.
        total_rows: Tổng số row.

    Returns:
        dict[str, object]: Báo cáo tổng hợp.
    """
    invalid_rows = len(errors)
    valid_rows = total_rows - invalid_rows
    return {
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "error_count": sum(len(items) for items in errors.values()),
        "errors": errors,
    }


def write_report(report: dict[str, object], output_path: Path) -> Path:
    """Ghi báo cáo validate ra file JSON.

    Args:
        report: Dữ liệu báo cáo.
        output_path: Đường dẫn file output.

    Returns:
        Path: Đường dẫn file đã ghi.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    return FileUtil.save_json_object(
        data=report,
        dir=output_path.parent,
        file_name=output_path.name,
    )


def _validate_answer_quality(row: QAItem) -> list[str]:
    """Kiểm tra chất lượng cơ bản của answer.

    Args:
        row: QA item.

    Returns:
        list[str]: Danh sách lỗi/cảnh báo nghiêm trọng.
    """
    errors: list[str] = []
    answer = row.answer.strip()
    if len(answer) < 80:
        errors.append("answer quá ngắn")
    if len(row.question.strip()) < 10:
        errors.append("question quá ngắn")
    if not _has_legal_content_restatement(answer=answer):
        errors.append("answer có thể chưa nhắc lại nội dung quy định")
    uncited_legal_sentences = _find_uncited_legal_sentences(answer=answer)
    if uncited_legal_sentences:
        errors.append(
            "câu chứa căn cứ pháp lý nhưng thiếu citation: "
            f"{uncited_legal_sentences[0][:120]}"
        )
    return errors


def _find_uncited_legal_sentences(answer: str) -> list[str]:
    """Tìm câu nhắc căn cứ pháp lý nhưng không có citation.

    Args:
        answer: Nội dung answer.

    Returns:
        list[str]: Danh sách câu thiếu citation.
    """
    sentences = re.split(r"(?<=[.!?])\s+", answer.strip())
    pattern = re.compile(r"\b(?:Điều|điều|Khoản|khoản|Điểm|điểm)\s+\d+")
    return [
        sentence.strip()
        for sentence in sentences
        if sentence.strip()
        and pattern.search(sentence)
        and not extract_citation_ids(answer=sentence)
    ]


def _has_legal_content_restatement(answer: str) -> bool:
    """Kiểm tra heuristic answer có nhắc lại nội dung quy định.

    Args:
        answer: Nội dung answer.

    Returns:
        bool: True nếu có dấu hiệu nhắc lại nội dung.
    """
    lowered = answer.lower()
    markers = [
        "quy định",
        "theo đó",
        "có quyền",
        "có nghĩa vụ",
        "phải",
        "không được",
        "được",
        "bị",
        "khi",
        "trường hợp",
        "điều kiện",
    ]
    has_marker = any(marker in lowered for marker in markers)
    has_citation = bool(extract_citation_ids(answer=answer))
    return has_marker and has_citation and len(answer.strip()) >= 100


def _looks_like_scenario_question(question: str) -> bool:
    """Kiểm tra heuristic câu hỏi scenario có tình tiết.

    Args:
        question: Câu hỏi.

    Returns:
        bool: True nếu có dấu hiệu tình huống.
    """
    lowered = question.lower()
    markers = [
        "tôi ",
        "chúng tôi",
        "ông ",
        "bà ",
        "anh ",
        "chị ",
        "công ty",
        "doanh nghiệp",
        "tp.",
        "tỉnh",
        "quận",
        "huyện",
        "năm ",
        "tháng",
        "ngày ",
        "trường hợp",
        "phải không",
        "cha",
        "mẹ",
        "vợ",
        "chồng",
        "con",
        "hợp đồng",
        "gây thiệt hại",
        "tai nạn",
        "ly hôn",
        "di sản",
        "thừa kế",
    ]
    if any(marker in lowered for marker in markers):
        return True

    fact_patterns = [
        r"\b\d{1,2}\s*tuổi\b",
        r"\b\d+(?:[.,]\d+)?\s*(?:triệu|tỷ|nghìn|đồng)\b",
        r"\b(?:ngày|tháng|năm)\s+\d",
    ]
    return any(re.search(pattern, lowered) for pattern in fact_patterns)


def _is_direct_case_question(question: str) -> bool:
    """Kiểm tra câu hỏi có yêu cầu áp dụng cho trường hợp cụ thể.

    Args:
        question: Câu hỏi.

    Returns:
        bool: True nếu là câu hỏi tình huống trực tiếp.
    """
    lowered = question.lower()
    markers = [
        "tôi ",
        "chúng tôi",
        "của tôi",
        "trường hợp của",
        "trong trường hợp này",
    ]
    return any(marker in lowered for marker in markers)


def _normalize_text(text: str) -> str:
    """Chuẩn hóa text để so sánh trùng.

    Args:
        text: Text đầu vào.

    Returns:
        str: Text đã chuẩn hóa.
    """
    lowered = text.lower().strip()
    lowered = re.sub(r"\s+", " ", lowered)
    lowered = re.sub(r"[\W_]+", " ", lowered, flags=re.UNICODE)
    return lowered.strip()
