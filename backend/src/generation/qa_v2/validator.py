"""Validate deterministic cho dataset QA thường V2.

Module này kiểm tra schema, citation/marker, variant semantics, question
quality và nhóm scenario theo contract ``GENERATED_QA_V2``. Validator không
gọi LLM và không drop row: mọi vi phạm được gắn status ``warning`` hoặc
``failed`` kèm ``status_reasons``.
"""

import re
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from src.common.custom_exception import CustomException
from src.generation.citation_utils import (
    extract_citation_ids,
    validate_citation_syntax,
)
from src.generation.qa_v2.context_adapter import (
    ArticleContextBundle,
    ContextAdapter,
)
from src.generation.qa_v2.models import (
    REFUSAL_ANSWER,
    ItemStatus,
    QAItemV2,
    ReasoningType,
    StatusReasonLevel,
    VariantType,
)
from src.generation.seed_catalog import extract_article_id
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(name="qa_v2_validator", filename="qa_v2_validator.log")

_QA_ID_PATTERN = re.compile(r"^QA_SCENARIO_V2_\d{6}$")
_QUESTION_REF_PATTERN = re.compile(
    r"\b(?:Điều|Khoản|Điểm)\s*(?:\d+|[a-zA-ZđĐ])\b",
    re.UNICODE | re.IGNORECASE,
)
_DOCUMENT_NAME_PATTERN = re.compile(
    r"(Bộ luật Dân sự|Bộ luật Hình sự|Bộ luật Lao động|"
    r"Luật Hôn nhân và Gia đình|Hiến pháp|Nghị định|Nghị quyết|Thông tư)",
    re.IGNORECASE,
)
_QUESTION_MARKER_PATTERN = re.compile(r"\[[^\]]*\d[^\]]*\]")
_PLACEHOLDER_PATTERN = re.compile(
    r"\b(?:anh|chị|ông|bà|cô|chú|em)\s+[A-Z]\b"
    r"|\bcông ty\s+[A-Z]\b"
    r"|\btài sản\s+[A-Z]\b",
    re.IGNORECASE,
)
_STANDALONE_PLACEHOLDER_PATTERN = re.compile(
    r"\b[A-Z]\s*(?:,|và)\s*[A-Z]\b",
    re.IGNORECASE,
)
_READ_BACK_PATTERN = re.compile(
    r"(theo quy định thì|pháp luật quy định gì|hãy nêu điều kiện|"
    r"điều này quy định(?: như thế nào)?)",
    re.IGNORECASE,
)
_TOKEN_PATTERN = re.compile(r"[0-9a-zA-Zà-ỹ]+")
_COPY_NGRAM_SIZE = 15


def validate_dataset_v2(
    input_dir: Path,
    output_report: Optional[Path] = None,
    context_file: Optional[Path] = None,
) -> dict[str, object]:
    """Validate file ``scenario_qa.jsonl`` trong thư mục output.

    Args:
        input_dir: Thư mục chứa dataset đã sinh.
        output_report: Đường dẫn file report; nếu None không ghi file.
        context_file: Đường dẫn context để đối chiếu; nếu None dùng mặc định.

    Returns:
        dict[str, object]: Báo cáo validate.

    Raises:
        CustomException: Khi chưa có file dataset hoặc context cần thiết bị lỗi.
    """
    dataset_path = input_dir / "scenario_qa.jsonl"
    if not dataset_path.exists():
        raise CustomException(
            message=f"Không tìm thấy file QA V2: {dataset_path}",
            status_code=404,
            error_code="QA_V2_FILE_NOT_FOUND",
        )
    rows = FileUtil.load_jsonl_file(file_path=dataset_path)
    resolved_context = context_file or (
        FileUtil.get_data_dir() / "processed" / "qa_selected_article_context.json"
    )
    bundles: Optional[dict[str, ArticleContextBundle]] = None
    if resolved_context.exists():
        adapter = ContextAdapter(context_path=resolved_context)
        bundles = adapter.build_bundles()
    report = validate_rows(rows=rows, bundles=bundles)
    if output_report is not None:
        write_report(report=report, output_path=output_report)
    return report


def validate_rows(
    rows: list[dict[str, object]],
    bundles: Optional[dict[str, ArticleContextBundle]] = None,
) -> dict[str, object]:
    """Validate danh sách row QA V2 và gán status cho row/group/Article.

    Args:
        rows: Danh sách row dạng dict.
        bundles: Mapping article_id -> bundle context để đối chiếu.

    Returns:
        dict[str, object]: Báo cáo gồm trạng thái, lý do, thống kê và coverage.
    """
    errors: dict[str, list[str]] = {}
    row_statuses: dict[str, dict[str, object]] = {}
    row_objects: dict[str, QAItemV2] = {}
    row_reasons: dict[str, list[dict[str, str]]] = {}
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()
    variant_counts: dict[str, int] = {}
    reasoning_counts: dict[str, int] = {}
    article_counts: dict[str, int] = {}
    group_rows: dict[tuple[str, str], list[str]] = {}
    content_ngrams = _build_content_ngrams(bundles=bundles)

    for index, raw_row in enumerate(rows, start=1):
        fallback_id = str(raw_row.get("id") or f"ROW_{index}")
        try:
            row = QAItemV2.model_validate(raw_row)
        except ValidationError as exc:
            message = f"schema không hợp lệ: {exc.errors()[0].get('msg', exc)}"
            errors[fallback_id] = [message]
            schema_reason = _reason(
                level=StatusReasonLevel.FAILED,
                code="SCHEMA_INVALID",
                message=message,
            )
            row_reasons[fallback_id] = [schema_reason]
            row_statuses[fallback_id] = {
                "status": ItemStatus.FAILED.value,
                "status_reasons": [schema_reason],
            }
            continue

        row_id = row.id
        reasons: list[dict[str, str]] = []
        for existing in row.status_reasons:
            if existing.level == StatusReasonLevel.FAILED:
                _append_reason(
                    reasons=reasons,
                    reason=_reason(
                        level=existing.level,
                        code=existing.code,
                        message=existing.message,
                    ),
                )
        if row.status == ItemStatus.OK and row.status_reasons:
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="STATUS_INCONSISTENT",
                    message="Row status=ok nhưng status_reasons khác rỗng.",
                ),
            )
        if row.status != ItemStatus.OK and not row.status_reasons:
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="STATUS_INCONSISTENT",
                    message="Row status khác ok nhưng status_reasons rỗng.",
                ),
            )

        _update_counts(
            row=row,
            variant_counts=variant_counts,
            reasoning_counts=reasoning_counts,
            article_counts=article_counts,
        )
        if not _QA_ID_PATTERN.match(row.id):
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="INVALID_ID_FORMAT",
                    message=f"id không đúng format QA_SCENARIO_V2_000001: {row.id}",
                ),
            )
        if row.id in seen_ids:
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="DUPLICATE_ID",
                    message="id bị trùng",
                ),
            )
        seen_ids.add(row.id)

        normalized_question = _normalize_text(text=row.question)
        if normalized_question in seen_questions:
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="DUPLICATE_QUESTION",
                    message="question bị trùng",
                ),
            )
        seen_questions.add(normalized_question)
        if not row.scenario_group_id.strip():
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="EMPTY_SCENARIO_GROUP_ID",
                    message="scenario_group_id rỗng",
                ),
            )
        if row.attempt < 1:
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=StatusReasonLevel.FAILED,
                    code="INVALID_ATTEMPT",
                    message="attempt phải >= 1",
                ),
            )
        _append_reasons(
            target=reasons,
            new_reasons=_validate_question(row=row, content_ngrams=content_ngrams),
        )
        _append_reasons(
            target=reasons,
            new_reasons=_validate_answer_and_citations(row=row, bundles=bundles),
        )
        _append_reasons(target=reasons, new_reasons=_validate_variant(row=row))

        row_objects[row_id] = row
        row_reasons[row_id] = reasons
        group_key = (row.article_id, row.scenario_group_id)
        group_rows.setdefault(group_key, []).append(row_id)

    repeated_opening_ids = _find_repeated_openings(row_objects=row_objects)
    for row_id in repeated_opening_ids:
        _append_reason(
            reasons=row_reasons[row_id],
            reason=_reason(
                level=StatusReasonLevel.WARNING,
                code="QUESTION_OPENING_REPEATED",
                message="Nhiều câu hỏi trong Article dùng cùng mẫu mở đầu.",
            ),
        )

    for row_id, row in row_objects.items():
        reasons = row_reasons[row_id]
        row.status = _status_from_reasons(reasons=reasons)
        serialized = _serialize_reasons(reasons=reasons)
        row_statuses[row_id] = {
            "status": row.status.value,
            "status_reasons": serialized,
        }
        failed_messages = [
            reason["message"]
            for reason in serialized
            if reason["level"] == StatusReasonLevel.FAILED.value
        ]
        if failed_messages:
            errors[row_id] = failed_messages

    groups = _validate_groups(
        row_objects=row_objects,
        row_reasons=row_reasons,
        group_rows=group_rows,
        bundles=bundles,
    )
    for row_id, row in row_objects.items():
        reasons = row_reasons[row_id]
        status = _status_from_reasons(reasons=reasons)
        serialized = _serialize_reasons(reasons=reasons)
        row_statuses[row_id] = {
            "status": status.value,
            "status_reasons": serialized,
        }
        failed_messages = [
            reason["message"]
            for reason in serialized
            if reason["level"] == StatusReasonLevel.FAILED.value
        ]
        if failed_messages:
            errors[row_id] = failed_messages

    articles = _build_article_statuses(
        row_objects=row_objects,
        row_reasons=row_reasons,
        group_rows=group_rows,
    )

    total_rows = len(rows)
    status_counts = {"ok": 0, "warning": 0, "failed": 0}
    for status_info in row_statuses.values():
        status_value = str(status_info["status"])
        status_counts[status_value] = status_counts.get(status_value, 0) + 1
    failed_rows = status_counts["failed"]
    report: dict[str, object] = {
        "total_rows": total_rows,
        "valid_rows": total_rows - failed_rows,
        "invalid_rows": failed_rows,
        "error_count": sum(len(items) for items in errors.values()),
        "status_counts": status_counts,
        "counts": {
            "by_status": status_counts,
            "by_variant_type": variant_counts,
            "by_reasoning_type": reasoning_counts,
            "by_article_id": article_counts,
        },
        "row_statuses": row_statuses,
        "groups": groups,
        "articles": articles,
        "errors": errors,
        "coverage_gaps": _find_coverage_gaps(bundles=bundles, counts=article_counts),
    }
    LOGGER.info(
        "Validate QA V2: ok=%s warning=%s failed=%s / %s row.",
        status_counts["ok"],
        status_counts["warning"],
        status_counts["failed"],
        total_rows,
    )
    return report


def validate_row_v2(
    raw_row: dict[str, object],
    bundle: Optional[ArticleContextBundle] = None,
) -> dict[str, object]:
    """Validate nội tại một row QA V2, không gồm cảnh báo mục tiêu group.

    Args:
        raw_row: Row QA V2 dạng dict.
        bundle: Context bundle của Article tương ứng.

    Returns:
        dict[str, object]: Trạng thái và danh sách reason của row.
    """
    try:
        row = QAItemV2.model_validate(raw_row)
    except ValidationError as exc:
        message = f"schema không hợp lệ: {exc.errors()[0].get('msg', exc)}"
        schema_reason = _reason(
            level=StatusReasonLevel.FAILED,
            code="SCHEMA_INVALID",
            message=message,
        )
        return {
            "status": ItemStatus.FAILED.value,
            "status_reasons": [schema_reason],
        }

    reasons: list[dict[str, str]] = []
    for existing in row.status_reasons:
        if existing.level == StatusReasonLevel.FAILED:
            _append_reason(
                reasons=reasons,
                reason=_reason(
                    level=existing.level,
                    code=existing.code,
                    message=existing.message,
                ),
            )
    if row.status == ItemStatus.OK and row.status_reasons:
        _append_reason(
            reasons=reasons,
            reason=_reason(
                level=StatusReasonLevel.FAILED,
                code="STATUS_INCONSISTENT",
                message="Row status=ok nhưng status_reasons khác rỗng.",
            ),
        )
    if row.status != ItemStatus.OK and not row.status_reasons:
        _append_reason(
            reasons=reasons,
            reason=_reason(
                level=StatusReasonLevel.FAILED,
                code="STATUS_INCONSISTENT",
                message="Row status khác ok nhưng status_reasons rỗng.",
            ),
        )
    if not _QA_ID_PATTERN.match(row.id):
        _append_reason(
            reasons=reasons,
            reason=_reason(
                level=StatusReasonLevel.FAILED,
                code="INVALID_ID_FORMAT",
                message=f"id không đúng format QA_SCENARIO_V2_000001: {row.id}",
            ),
        )
    if not row.scenario_group_id.strip():
        _append_reason(
            reasons=reasons,
            reason=_reason(
                level=StatusReasonLevel.FAILED,
                code="EMPTY_SCENARIO_GROUP_ID",
                message="scenario_group_id rỗng",
            ),
        )
    if row.attempt < 1:
        _append_reason(
            reasons=reasons,
            reason=_reason(
                level=StatusReasonLevel.FAILED,
                code="INVALID_ATTEMPT",
                message="attempt phải >= 1",
            ),
        )
    bundles = {bundle.article_id: bundle} if bundle is not None else None
    content_ngrams = _build_content_ngrams(bundles=bundles)
    _append_reasons(
        target=reasons,
        new_reasons=_validate_question(row=row, content_ngrams=content_ngrams),
    )
    _append_reasons(
        target=reasons,
        new_reasons=_validate_answer_and_citations(row=row, bundles=bundles),
    )
    _append_reasons(target=reasons, new_reasons=_validate_variant(row=row))
    status = _status_from_reasons(reasons=reasons)
    return {
        "status": status.value,
        "status_reasons": _serialize_reasons(reasons=reasons),
    }


def write_report(report: dict[str, object], output_path: Path) -> Path:
    """Ghi báo cáo validate ra file JSON.

    Args:
        report: Dữ liệu báo cáo.
        output_path: Đường dẫn file output.

    Returns:
        Path: Đường dẫn file đã ghi.
    """
    return FileUtil.save_json_object(
        data=report,
        dir=output_path.parent,
        file_name=output_path.name,
    )


def _reason(
    level: StatusReasonLevel,
    code: str,
    message: str,
) -> dict[str, str]:
    """Tạo một reason dạng dict JSON.

    Args:
        level: Mức warning/failed.
        code: Mã ổn định.
        message: Mô tả lỗi/cảnh báo.

    Returns:
        dict[str, str]: Reason đã chuẩn hóa.
    """
    return {"level": level.value, "code": code, "message": message}


def _append_reason(reasons: list[dict[str, str]], reason: dict[str, str]) -> None:
    """Thêm reason nếu chưa có cùng level/code/message.

    Args:
        reasons: Danh sách reason đích.
        reason: Reason cần thêm.
    """
    if reason in reasons:
        return
    reasons.append(reason)


def _append_reasons(
    target: list[dict[str, str]],
    new_reasons: list[dict[str, str]],
) -> None:
    """Thêm nhiều reason vào danh sách đích, bỏ trùng.

    Args:
        target: Danh sách reason đích.
        new_reasons: Các reason cần thêm.
    """
    for reason in new_reasons:
        _append_reason(reasons=target, reason=reason)


def _serialize_reasons(reasons: list[dict[str, str]]) -> list[dict[str, str]]:
    """Trả về bản sao danh sách reason để gán vào report.

    Args:
        reasons: Danh sách reason.

    Returns:
        list[dict[str, str]]: Danh sách reason đã copy.
    """
    return [dict(reason) for reason in reasons]


def _status_from_reasons(reasons: list[dict[str, str]]) -> ItemStatus:
    """Suy ra status row từ danh sách reason.

    Args:
        reasons: Danh sách reason của row.

    Returns:
        ItemStatus: failed nếu có hard error, warning nếu có soft warning.
    """
    if any(reason["level"] == StatusReasonLevel.FAILED.value for reason in reasons):
        return ItemStatus.FAILED
    if reasons:
        return ItemStatus.WARNING
    return ItemStatus.OK


def _update_counts(
    row: QAItemV2,
    variant_counts: dict[str, int],
    reasoning_counts: dict[str, int],
    article_counts: dict[str, int],
) -> None:
    """Cập nhật thống kê theo variant, reasoning và article.

    Args:
        row: QA row hợp lệ schema.
        variant_counts: Bộ đếm variant.
        reasoning_counts: Bộ đếm reasoning.
        article_counts: Bộ đếm article.
    """
    variant_key = row.variant_type.value
    reasoning_key = row.reasoning_type.value
    variant_counts[variant_key] = variant_counts.get(variant_key, 0) + 1
    reasoning_counts[reasoning_key] = reasoning_counts.get(reasoning_key, 0) + 1
    article_counts[row.article_id] = article_counts.get(row.article_id, 0) + 1


def _validate_question(
    row: QAItemV2,
    content_ngrams: dict[str, set[tuple[str, ...]]],
) -> list[dict[str, str]]:
    """Kiểm tra chất lượng câu hỏi.

    Args:
        row: QA row cần kiểm tra.
        content_ngrams: N-gram nội dung luật theo article.

    Returns:
        list[dict[str, str]]: Danh sách reason.
    """
    reasons: list[dict[str, str]] = []
    question = row.question.strip()
    if len(question) < 20:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_TOO_SHORT",
                message="question quá ngắn",
            )
        )
    if _QUESTION_REF_PATTERN.search(question):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_HAS_PROVISION_REF",
                message="question nhắc trực tiếp Điều/Khoản/Điểm",
            )
        )
    if _DOCUMENT_NAME_PATTERN.search(question):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_HAS_DOCUMENT_NAME",
                message="question nhắc tên văn bản làm căn cứ",
            )
        )
    if _QUESTION_MARKER_PATTERN.search(question):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_HAS_MARKER",
                message="question chứa marker citation",
            )
        )
    if _READ_BACK_PATTERN.search(question):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_READ_BACK_LAW",
                message="question hỏi kiểu đọc lại điều luật",
            )
        )
    if _PLACEHOLDER_PATTERN.search(question) or (
        _STANDALONE_PLACEHOLDER_PATTERN.search(question)
    ):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_PLACEHOLDER_NAME",
                message="question dùng tên placeholder A/B/X/Y",
            )
        )
    if _has_copied_content(
        question=question,
        ngrams=content_ngrams.get(row.article_id, set()),
    ):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="QUESTION_COPIED_CONTENT",
                message="question sao chép cụm dài từ nội dung điều luật",
            )
        )
    return reasons


def _validate_answer_and_citations(
    row: QAItemV2,
    bundles: Optional[dict[str, ArticleContextBundle]],
) -> list[dict[str, str]]:
    """Kiểm tra answer, marker, relevant_laws và law nhiễu.

    Args:
        row: QA row cần kiểm tra.
        bundles: Mapping article_id -> bundle context.

    Returns:
        list[dict[str, str]]: Danh sách reason.
    """
    reasons: list[dict[str, str]] = []
    answer = row.answer.strip()

    if len(answer) < 40 and row.variant_type != VariantType.KHONG_CO_CAN_CU:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="ANSWER_TOO_SHORT",
                message="answer quá ngắn",
            )
        )
    for syntax_error in validate_citation_syntax(answer=answer):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="INVALID_CITATION_SYNTAX",
                message=syntax_error,
            )
        )
    cited_ids = extract_citation_ids(answer=answer)
    law_ids = [law.citation_id for law in row.relevant_laws]

    if row.variant_type == VariantType.KHONG_CO_CAN_CU:
        if row.reasoning_type != ReasoningType.NO_BASIS_REFUSAL:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="INVALID_REFUSAL_REASONING_TYPE",
                    message="KHONG_CO_CAN_CU phải dùng no_basis_refusal",
                )
            )
        if cited_ids:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="REFUSAL_HAS_CITATION",
                    message="KHONG_CO_CAN_CU không được có marker citation",
                )
            )
        refusal_law_ids = [law.citation_id for law in row.relevant_laws]
        if not row.relevant_laws:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="EMPTY_RELEVANT_LAWS",
                    message="KHONG_CO_CAN_CU phải giữ relevant_laws từ context",
                )
            )
        if len(refusal_law_ids) != len(set(refusal_law_ids)):
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="DUPLICATE_LAW_IDS",
                    message="citation_id trong relevant_laws bị trùng",
                )
            )
        if refusal_law_ids != sorted(refusal_law_ids):
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="RELEVANT_LAWS_NOT_SORTED",
                    message="relevant_laws phải sort tăng dần theo citation_id",
                )
            )
        if not 1 <= len(row.relevant_laws) <= 2:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="INVALID_METADATA_LAW_COUNT",
                    message="KHONG_CO_CAN_CU cần 1-2 law metadata từ context",
                )
            )
        if not row.relevant_documents:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="EMPTY_RELEVANT_DOCUMENTS",
                    message="relevant_documents rỗng",
                )
            )
        refusal_doc_ids = [doc.document_id for doc in row.relevant_documents]
        if len(refusal_doc_ids) != len(set(refusal_doc_ids)):
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="DUPLICATE_RELEVANT_DOCUMENTS",
                    message="relevant_documents bị trùng document_id",
                )
            )
        if set(refusal_doc_ids) != {law.document_id for law in row.relevant_laws}:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="RELEVANT_DOCUMENTS_MISMATCH",
                    message="relevant_documents không khớp tập document của relevant_laws",
                )
            )
        bundle = bundles.get(row.article_id) if bundles is not None else None
        if bundle is not None:
            candidate_map = {
                candidate.candidate_id: candidate for candidate in bundle.candidates
            }
            for law in row.relevant_laws:
                candidate = candidate_map.get(law.citation_id)
                if candidate is None or candidate.node_id != law.node_id:
                    reasons.append(
                        _reason(
                            level=StatusReasonLevel.FAILED,
                            code="REFUSAL_CONTEXT_LAWS_MISMATCH",
                            message=(
                                "relevant_laws của KHONG_CO_CAN_CU phải khớp "
                                "candidate_id/node_id trong provision_context"
                            ),
                        )
                    )
                    break
        if answer != REFUSAL_ANSWER:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="INVALID_REFUSAL_ANSWER",
                    message=(
                        "answer KHONG_CO_CAN_CU phải đúng duy nhất câu: "
                        f"{REFUSAL_ANSWER}"
                    ),
                )
            )
        return reasons

    cited_count = len(cited_ids)
    if not cited_ids:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="MISSING_CITATIONS",
                message="answer không có inline citation",
            )
        )
    cited_id_set = set(cited_ids)
    if len(law_ids) != len(set(law_ids)):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="DUPLICATE_LAW_IDS",
                message="citation_id trong relevant_laws bị trùng",
            )
        )
    if law_ids != sorted(law_ids):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="RELEVANT_LAWS_NOT_SORTED",
                message="relevant_laws phải sort tăng dần theo citation_id",
            )
        )
    if not row.relevant_laws:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="EMPTY_RELEVANT_LAWS",
                message="relevant_laws rỗng",
            )
        )
    if not cited_id_set.issubset(set(law_ids)):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="CITED_LAW_MISMATCH",
                message="marker citation trong answer không khớp citation_id trong relevant_laws",
            )
        )
    cited_law_count = sum(1 for law_id in law_ids if law_id in cited_id_set)
    distractor_count = len(law_ids) - cited_law_count
    if distractor_count < 0 or distractor_count > 2:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="INVALID_DISTRACTOR_COUNT",
                message="relevant_laws chỉ được gắn tối đa 2 provision nhiễu",
            )
        )
    if not row.relevant_documents:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="EMPTY_RELEVANT_DOCUMENTS",
                message="relevant_documents rỗng",
            )
        )

    doc_ids = [doc.document_id for doc in row.relevant_documents]
    if len(doc_ids) != len(set(doc_ids)):
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="DUPLICATE_RELEVANT_DOCUMENTS",
                message="relevant_documents bị trùng document_id",
            )
        )
    law_doc_ids = {law.document_id for law in row.relevant_laws}
    if set(doc_ids) != law_doc_ids:
        reasons.append(
            _reason(
                level=StatusReasonLevel.FAILED,
                code="RELEVANT_DOCUMENTS_MISMATCH",
                message="relevant_documents không khớp tập document của relevant_laws",
            )
        )

    normalized_answer = _normalize_whitespace(text=answer).lower()
    bundle = bundles.get(row.article_id) if bundles is not None else None
    candidate_by_node: dict[str, object] = {}
    if bundle is not None:
        candidate_by_node = {
            candidate.node_id: candidate for candidate in bundle.candidates
        }
    cited_node_ids = {
        law.node_id for law in row.relevant_laws if law.citation_id in cited_ids
    }
    seen_nodes: set[str] = set()

    for law_position, law in enumerate(row.relevant_laws):
        is_cited = law.citation_id in cited_id_set
        node_prefix = f"law {law.citation_id} ({law.node_id})"
        if not law.content.strip():
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="LAW_EMPTY_CONTENT",
                    message=f"{node_prefix} có content rỗng",
                )
            )
        if law.node_id in seen_nodes:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="DUPLICATE_LAW_NODE",
                    message=f"{node_prefix} bị trùng node_id",
                )
            )
        seen_nodes.add(law.node_id)
        if law.document_id and not law.node_id.startswith(law.document_id):
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="LAW_DOCUMENT_NODE_MISMATCH",
                    message=f"node_id không khớp document_id: {law.node_id}",
                )
            )
        if law.hierarchy.article is None:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="LAW_MISSING_ARTICLE_HIERARCHY",
                    message=f"hierarchy.article rỗng: {law.node_id}",
                )
            )
        citation_lower = law.citation.strip().lower()
        if law.hierarchy.point is not None:
            if not citation_lower.startswith("điểm "):
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_CITATION_LEVEL_MISMATCH",
                        message=f"citation không đúng cấp Điểm: {law.citation}",
                    )
                )
        elif law.hierarchy.clause is not None:
            if not citation_lower.startswith("khoản "):
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_CITATION_LEVEL_MISMATCH",
                        message=f"citation không đúng cấp Khoản: {law.citation}",
                    )
                )
        elif not citation_lower.startswith("điều "):
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="LAW_CITATION_LEVEL_MISMATCH",
                    message=f"citation không đúng cấp Điều: {law.citation}",
                )
            )
        if is_cited:
            if (
                _normalize_whitespace(text=law.citation).lower()
                not in normalized_answer
            ):
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="ANSWER_MISSING_FULL_CITATION",
                        message=f"answer thiếu citation đầy đủ: {law.citation}",
                    )
                )
        else:
            if law.citation_id in cited_ids:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="DISTRACTOR_HAS_MARKER",
                        message=f"law nhiễu {law.node_id} không được có marker",
                    )
                )
            if law.node_id in cited_node_ids:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="DISTRACTOR_DUPLICATES_CITED",
                        message=f"law nhiễu trùng provision đã cite: {law.node_id}",
                    )
                )
        if bundle is not None:
            candidate = candidate_by_node.get(law.node_id)
            if candidate is None:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_NOT_IN_CONTEXT",
                        message=f"node_id ngoài context của Article: {law.node_id}",
                    )
                )
                continue
            if law.document_id != candidate.document_id:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_METADATA_MISMATCH",
                        message=f"document_id không khớp context: {law.node_id}",
                    )
                )
            if law.document_name != candidate.document_name:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_METADATA_MISMATCH",
                        message=f"document_name không khớp context: {law.node_id}",
                    )
                )
            if law.citation != candidate.citation:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_METADATA_MISMATCH",
                        message=f"citation không khớp context: {law.node_id}",
                    )
                )
            if law.content != candidate.content:
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_METADATA_MISMATCH",
                        message=f"content không khớp context: {law.node_id}",
                    )
                )
            if law.hierarchy.model_dump() != candidate.hierarchy.model_dump():
                reasons.append(
                    _reason(
                        level=StatusReasonLevel.FAILED,
                        code="LAW_METADATA_MISMATCH",
                        message=f"hierarchy không khớp context: {law.node_id}",
                    )
                )
    return reasons


def _validate_variant(row: QAItemV2) -> list[dict[str, str]]:
    """Kiểm tra quy tắc đặc thù theo variant_type.

    Args:
        row: QA row cần kiểm tra.

    Returns:
        list[dict[str, str]]: Danh sách reason.
    """
    reasons: list[dict[str, str]] = []
    answer = row.answer.strip()
    cited_count = len(extract_citation_ids(answer=answer))

    if row.variant_type == VariantType.DU_DIEU_KIEN:
        if not row.relevant_laws:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="VARIANT_MISSING_CITATION",
                    message="DU_DIEU_KIEN phải có citation",
                )
            )
    elif row.variant_type == VariantType.NGOAI_LE_TRONG_DIEU:
        if cited_count < 1:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="VARIANT_MISSING_CITATION",
                    message="NGOAI_LE_TRONG_DIEU phải có citation",
                )
            )
    elif row.variant_type == VariantType.NGOAI_LE_DIEU_KHAC:
        if row.reasoning_type != ReasoningType.MULTI_HOP:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="INVALID_EXCEPTION_REASONING_TYPE",
                    message="NGOAI_LE_DIEU_KHAC bắt buộc multi_hop",
                )
            )
        if cited_count < 2:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="EXTERNAL_EXCEPTION_MISSING_CITATIONS",
                    message="NGOAI_LE_DIEU_KHAC phải cite ít nhất 2 provision",
                )
            )
        if not _has_external_article_law(
            row=row, cited_ids=extract_citation_ids(answer=answer)
        ):
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="EXTERNAL_EXCEPTION_MISSING_OTHER_ARTICLE",
                    message="NGOAI_LE_DIEU_KHAC phải cite provision từ Điều khác",
                )
            )
    elif row.variant_type == VariantType.THAM_CHIEU:
        if cited_count < 2:
            reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="REFERENCE_MISSING_CITATIONS",
                    message="THAM_CHIEU phải cite quy tắc chính và provision dẫn chiếu",
                )
            )
    return reasons


def _validate_groups(
    row_objects: dict[str, QAItemV2],
    row_reasons: dict[str, list[dict[str, str]]],
    group_rows: dict[tuple[str, str], list[str]],
    bundles: Optional[dict[str, ArticleContextBundle]],
) -> dict[str, dict[str, object]]:
    """Kiểm tra mục tiêu mềm theo group và gắn warning cho các row.

    Args:
        row_objects: Mapping row_id -> QAItemV2.
        row_reasons: Mapping row_id -> danh sách reason (bị cập nhật).
        group_rows: Mapping (article_id, group_id) -> row_ids.
        bundles: Mapping article_id -> bundle context.

    Returns:
        dict[str, dict[str, object]]: Trạng thái từng group.
    """
    groups: dict[str, dict[str, object]] = {}
    for (article_id, group_id), row_ids in group_rows.items():
        group_key = f"{article_id}/{group_id}"
        group_reasons: list[dict[str, str]] = []
        variants = {
            row_objects[row_id].variant_type.value
            for row_id in row_ids
            if row_id in row_objects
        }
        has_base = VariantType.DU_DIEU_KIEN.value in variants
        if not has_base:
            group_reasons.append(
                _reason(
                    level=StatusReasonLevel.WARNING,
                    code="GROUP_MISSING_BASE",
                    message=f"Group {group_key} thiếu base DU_DIEU_KIEN.",
                )
            )
        phan_thuc_count = sum(
            1
            for row_id in row_ids
            if row_objects.get(row_id) is not None
            and row_objects[row_id].variant_type == VariantType.PHAN_THUC
        )
        base_count = sum(
            1
            for row_id in row_ids
            if row_objects.get(row_id) is not None
            and row_objects[row_id].variant_type == VariantType.DU_DIEU_KIEN
        )
        target_phan_thuc = 3 * max(base_count, 1)
        if phan_thuc_count < target_phan_thuc:
            group_reasons.append(
                _reason(
                    level=StatusReasonLevel.WARNING,
                    code="GROUP_PHAN_THUC_LT_3",
                    message=(
                        f"Group {group_key} chỉ có {phan_thuc_count} biến thể "
                        f"PHAN_THUC, dưới mục tiêu tối thiểu {target_phan_thuc}."
                    ),
                )
            )
        khong_count = sum(
            1
            for row_id in row_ids
            if row_objects.get(row_id) is not None
            and row_objects[row_id].variant_type == VariantType.KHONG_CO_CAN_CU
        )
        if khong_count != 1:
            group_reasons.append(
                _reason(
                    level=StatusReasonLevel.WARNING,
                    code="GROUP_KHONG_CO_CAN_CU_COUNT",
                    message=(
                        f"Group {group_key} có {khong_count} câu KHONG_CO_CAN_CU, "
                        "cần đúng 1 câu."
                    ),
                )
            )
        bundle = bundles.get(article_id) if bundles is not None else None
        if bundle is not None:
            requirements = _supporting_requirements(bundle=bundle)
            if requirements["exception"] and not (
                {
                    VariantType.NGOAI_LE_TRONG_DIEU.value,
                    VariantType.NGOAI_LE_DIEU_KHAC.value,
                }
                & variants
            ):
                group_reasons.append(
                    _reason(
                        level=StatusReasonLevel.WARNING,
                        code="GROUP_MISSING_EXCEPTION_VARIANT",
                        message=(
                            f"Group {group_key} thiếu biến thể NGOAI_LE_* dù context "
                            "có ngoại lệ."
                        ),
                    )
                )
            if (
                requirements["reference"]
                and VariantType.THAM_CHIEU.value not in variants
            ):
                group_reasons.append(
                    _reason(
                        level=StatusReasonLevel.WARNING,
                        code="GROUP_MISSING_REFERENCE_VARIANT",
                        message=(
                            f"Group {group_key} thiếu biến thể THAM_CHIEU dù context "
                            "có nội dung dẫn chiếu."
                        ),
                    )
                )

        if group_reasons:
            for row_id in row_ids:
                if row_id not in row_reasons:
                    continue
                for reason in group_reasons:
                    prefixed = dict(reason)
                    prefixed["message"] = f"{reason['message']} (row {row_id})"
                    _append_reason(reasons=row_reasons[row_id], reason=prefixed)

        has_failed = any(
            _status_from_reasons(reasons=row_reasons.get(row_id, []))
            == ItemStatus.FAILED
            for row_id in row_ids
        )
        has_warning = any(
            _status_from_reasons(reasons=row_reasons.get(row_id, []))
            == ItemStatus.WARNING
            for row_id in row_ids
        )
        if has_failed:
            status = ItemStatus.FAILED
        elif has_warning or group_reasons:
            status = ItemStatus.WARNING
        else:
            status = ItemStatus.OK
        serialized_group_reasons = _serialize_reasons(reasons=group_reasons)
        if status == ItemStatus.FAILED and not serialized_group_reasons:
            serialized_group_reasons.append(
                _reason(
                    level=StatusReasonLevel.FAILED,
                    code="GROUP_HAS_FAILED_ROW",
                    message=f"Group {group_key} có row failed.",
                )
            )
        groups[group_key] = {
            "article_id": article_id,
            "scenario_group_id": group_id,
            "status": status.value,
            "status_reasons": serialized_group_reasons,
            "row_ids": row_ids,
        }
    return groups


def _build_article_statuses(
    row_objects: dict[str, QAItemV2],
    row_reasons: dict[str, list[dict[str, str]]],
    group_rows: dict[tuple[str, str], list[str]],
) -> dict[str, dict[str, object]]:
    """Tổng hợp trạng thái từng Article từ row và group.

    Args:
        row_objects: Mapping row_id -> QAItemV2.
        row_reasons: Mapping row_id -> danh sách reason.
        group_rows: Mapping (article_id, group_id) -> row_ids.

    Returns:
        dict[str, dict[str, object]]: Trạng thái từng Article.
    """
    articles: dict[str, dict[str, object]] = {}
    for article_id, group_id in group_rows:
        articles.setdefault(
            article_id,
            {
                "status": ItemStatus.OK.value,
                "status_reasons": [],
                "status_counts": {"ok": 0, "warning": 0, "failed": 0},
                "group_status": {},
            },
        )
    for row_id, row in row_objects.items():
        article_info = articles.get(row.article_id)
        if article_info is None:
            continue
        status = _status_from_reasons(reasons=row_reasons.get(row_id, []))
        counts = article_info["status_counts"]
        if isinstance(counts, dict):
            counts[status.value] = counts.get(status.value, 0) + 1
        if status != ItemStatus.OK:
            article_info["status"] = ItemStatus.WARNING.value
        article_reasons = article_info["status_reasons"]
        if isinstance(article_reasons, list):
            for reason in row_reasons.get(row_id, []):
                _append_reason(reasons=article_reasons, reason=dict(reason))
    for (article_id, group_id), row_ids in group_rows.items():
        article_info = articles.get(article_id)
        if article_info is None:
            continue
        group_status_map = article_info["group_status"]
        if not isinstance(group_status_map, dict):
            continue
        row_statuses = [
            _status_from_reasons(reasons=row_reasons.get(row_id, []))
            for row_id in row_ids
        ]
        if any(status == ItemStatus.FAILED for status in row_statuses):
            group_status = ItemStatus.FAILED.value
        elif any(status == ItemStatus.WARNING for status in row_statuses):
            group_status = ItemStatus.WARNING.value
        else:
            group_status = ItemStatus.OK.value
        group_status_map[group_id] = group_status
    return articles


def _supporting_requirements(bundle: ArticleContextBundle) -> dict[str, bool]:
    """Xác định context có ngoại lệ hoặc nội dung dẫn chiếu hay không.

    Args:
        bundle: Bundle context của Article.

    Returns:
        dict[str, bool]: Cờ ``exception`` và ``reference``.
    """
    has_exception = False
    has_reference = False
    for entry in bundle.supporting_context:
        if not isinstance(entry, dict):
            continue
        role = str(entry.get("role") or "").lower()
        relation = str(entry.get("relation") or "").lower()
        if "exception" in role or "ngoai" in role:
            has_exception = True
        elif "reference" in role or "dẫn" in role or "dan" in role:
            has_reference = True
        elif "exception" in relation:
            has_exception = True
        elif entry.get("nodes"):
            has_reference = True
    return {"exception": has_exception, "reference": has_reference}


def _has_external_article_law(
    row: QAItemV2,
    cited_ids: list[int],
) -> bool:
    """Kiểm tra có law được cite thuộc Article khác Article trung tâm.

    Args:
        row: QA row cần kiểm tra.
        cited_ids: Citation ID thực sự xuất hiện trong answer.

    Returns:
        bool: True nếu có provision được cite từ Article khác.
    """
    cited_set = set(cited_ids)
    for law in row.relevant_laws:
        if law.citation_id not in cited_set:
            continue
        try:
            article_id = extract_article_id(node_id=law.node_id)
        except CustomException:
            continue
        if article_id != row.article_id:
            return True
    return False


def _find_repeated_openings(row_objects: dict[str, QAItemV2]) -> set[str]:
    """Tìm các row dùng chung mẫu mở đầu quá nhiều trong cùng Article.

    Args:
        row_objects: Mapping row_id -> QAItemV2.

    Returns:
        set[str]: Các row_id cần gắn warning mẫu mở đầu.
    """
    openings: dict[tuple[str, str], list[str]] = {}
    for row_id, row in row_objects.items():
        tokens = _tokenize(text=row.question)
        opening = " ".join(tokens[:4])
        if not opening:
            continue
        openings.setdefault((row.article_id, opening), []).append(row_id)
    repeated: set[str] = set()
    for row_ids in openings.values():
        if len(row_ids) > 3:
            repeated.update(row_ids)
    return repeated


def _build_content_ngrams(
    bundles: Optional[dict[str, ArticleContextBundle]],
) -> dict[str, set[tuple[str, ...]]]:
    """Tạo tập n-gram nội dung pháp lý theo Article.

    Args:
        bundles: Mapping article_id -> bundle.

    Returns:
        dict[str, set[tuple[str, ...]]]: N-gram theo article.
    """
    result: dict[str, set[tuple[str, ...]]] = {}
    if bundles is None:
        return result
    for article_id, bundle in bundles.items():
        ngrams: set[tuple[str, ...]] = set()
        texts = [str(bundle.article_context.get("content", ""))]
        texts.extend(candidate.content for candidate in bundle.candidates)
        for text in texts:
            tokens = _tokenize(text=text)
            if len(tokens) < _COPY_NGRAM_SIZE:
                continue
            for index in range(len(tokens) - _COPY_NGRAM_SIZE + 1):
                ngrams.add(tuple(tokens[index : index + _COPY_NGRAM_SIZE]))
        result[article_id] = ngrams
    return result


def _has_copied_content(
    question: str,
    ngrams: set[tuple[str, ...]],
) -> bool:
    """Kiểm tra question trùng n-gram dài với nội dung luật.

    Args:
        question: Câu hỏi.
        ngrams: Tập n-gram nội dung luật.

    Returns:
        bool: True nếu có cụm trùng dài.
    """
    if not ngrams:
        return False
    tokens = _tokenize(text=question)
    if len(tokens) < _COPY_NGRAM_SIZE:
        return False
    for index in range(len(tokens) - _COPY_NGRAM_SIZE + 1):
        if tuple(tokens[index : index + _COPY_NGRAM_SIZE]) in ngrams:
            return True
    return False


def _find_coverage_gaps(
    bundles: Optional[dict[str, ArticleContextBundle]],
    counts: dict[str, int],
) -> list[str]:
    """Tìm các Article trong context chưa có row nào.

    Args:
        bundles: Mapping article_id -> bundle.
        counts: Số row theo article_id.

    Returns:
        list[str]: Danh sách article_id chưa có QA.
    """
    if bundles is None:
        return []
    return [article_id for article_id in bundles if counts.get(article_id, 0) == 0]


def _tokenize(text: str) -> list[str]:
    """Tách token chữ/số Unicode từ text.

    Args:
        text: Text đầu vào.

    Returns:
        list[str]: Danh sách token đã lowercase.
    """
    return _TOKEN_PATTERN.findall(text.lower())


def _normalize_whitespace(text: str) -> str:
    """Chuẩn hóa khoảng trắng trong text.

    Args:
        text: Text đầu vào.

    Returns:
        str: Text đã chuẩn hóa.
    """
    return re.sub(r"\s+", " ", text.strip())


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
