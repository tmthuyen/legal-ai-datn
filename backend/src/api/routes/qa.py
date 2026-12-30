"""
qa.py
Route truy vấn pipeline QA.
"""

import json
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from src.api.api_schemas import (
    ApiResponse,
    ConfigData,
    ErrorResponse,
    PaginatedResponse,
    QaAdminRunSummaryResponse,
    QaAdminStatsResponse,
    QaConversationCreateRequest,
    QaConversationUpdateRequest,
    QaFeedbackResponse,
    QaFeedbackUpsertRequest,
    QaRunDetailResponse,
    QaRunSummaryResponse,
    QaStreamRequest,
    QaSyncRequest,
    QaSyncResult,
    QuestionAnsweringRequest,
    QuestionAnsweringResult,
    RagConversationResponse,
    RagMessageResponse,
    SuccessResponse,
    serialize_qa_stream_event,
)
from src.api.dependencies import (
    get_config_data,
    get_conversation_service,
    get_current_user,
    get_db_session,
    get_rag_service,
)
from src.api.responses import paginated_response, success
from src.common.security import AuthenticatedUser
from src.rag.conversation_service import ConversationService
from src.rag.rag_service import LegalRAGAdapterService, LegalRAGService
from src.utils.logger import setup_logger

router = APIRouter(tags=["qa"])
logger = setup_logger("qa_route", "qa_route.log")


def to_sse(event: str, data: dict) -> str:
    """Chuyển một event thành chuỗi SSE.

    Args:
        event: Tên event.
        data: Payload của event.

    Returns:
        str: Chuỗi SSE đúng định dạng.
    """
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _stream_response(
    service: LegalRAGService,
    body: QuestionAnsweringRequest,
    config_data: ConfigData,
) -> StreamingResponse:
    """Tạo StreamingResponse cho pipeline RAG legacy.

    Args:
        service: Service RAG dùng chung.
        body: Payload câu hỏi và mode.
        config_data: Cấu hình runtime.

    Returns:
        StreamingResponse: Response SSE.
    """

    def event_stream():
        try:
            for item in service.run_pipeline(
                input=body.input,
                mode=body.mode,
                config_data=config_data,
            ):
                yield to_sse(item["event"], item["data"])
        except Exception:
            logger.exception("Lỗi khi chạy pipeline QA")
            yield to_sse("error", {"message": "Không thể xử lý yêu cầu lúc này."})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _stream_response_v2(
    service: LegalRAGService,
    body: QaStreamRequest,
    config_data: ConfigData,
) -> StreamingResponse:
    """Tạo StreamingResponse SSE camelCase theo contract V2.

    Args:
        service: Service RAG dùng chung.
        body: Payload câu hỏi và mode.
        config_data: Cấu hình runtime.

    Returns:
        StreamingResponse: Response SSE.
    """

    def event_stream():
        try:
            for item in service.run_pipeline(
                input=body.input,
                mode=body.mode,
                config_data=config_data,
            ):
                event = item["event"]
                data = serialize_qa_stream_event(event, item.get("data", {}))
                yield to_sse(event, data)
        except Exception:
            logger.exception("Lỗi khi chạy pipeline QA stream")
            yield to_sse(
                "error",
                serialize_qa_stream_event(
                    "error",
                    {
                        "error_code": "INTERNAL_ERROR",
                        "message": "Không thể xử lý yêu cầu lúc này.",
                        "run_id": None,
                    },
                ),
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/qa/test",
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Test RAG streaming (không lưu database)",
)
def question_answering_test(
    body: QuestionAnsweringRequest,
    service: LegalRAGService = Depends(get_rag_service),
    config_data: ConfigData = Depends(get_config_data),
):
    """Chạy pipeline RAG streaming cho mục đích test UI.

    Args:
        body: Câu hỏi và mode (`content` hoặc `scenario`).
        service: Service RAG dùng chung được inject từ app state.
        config_data: Cấu hình runtime.

    Returns:
        StreamingResponse: SSE gồm meta, step, delta, done hoặc error.
    """
    return _stream_response(service=service, body=body, config_data=config_data)


@router.post(
    "/qa/ask",
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Xử lý câu hỏi và trả lời (RAG pipeline)",
)
def question_answering(
    body: QuestionAnsweringRequest,
    service: LegalRAGService = Depends(get_rag_service),
    config_data: ConfigData = Depends(get_config_data),
):
    """Chạy pipeline RAG streaming.

    Args:
        body: Câu hỏi và mode (`content` hoặc `scenario`).
        service: Service RAG dùng chung được inject từ app state.
        config_data: Cấu hình runtime.

    Returns:
        StreamingResponse: SSE gồm meta, step, delta, done hoặc error.
    """
    return _stream_response(service=service, body=body, config_data=config_data)


@router.post(
    "/qa/ask/sync",
    response_model=ApiResponse[QuestionAnsweringResult],
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Xử lý câu hỏi và trả lời đồng bộ (không streaming)",
)
def question_answering_sync(
    body: QuestionAnsweringRequest,
    service: LegalRAGService = Depends(get_rag_service),
    config_data: ConfigData = Depends(get_config_data),
) -> SuccessResponse[QuestionAnsweringResult]:
    """Chạy pipeline RAG đồng bộ và trả toàn bộ kết quả trong một response.

    Args:
        body: Câu hỏi và mode (`content` hoặc `scenario`).
        service: Service RAG dùng chung được inject từ app state.
        config_data: Dữ liệu cấu hình.

    Returns:
        SuccessResponse[QuestionAnsweringResult]: Envelope thành công bọc kết quả QA.
    """
    result = service.run_pipeline_sync(
        input=body.input,
        mode=body.mode,
        config_data=config_data,
    )
    return success(QuestionAnsweringResult(**result), message="Trả lời thành công")


@router.post(
    "/qa/stream",
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="QA streaming V2 (SSE, không auth, không DB)",
)
def question_answering_stream_v2(
    body: QaStreamRequest,
    service: LegalRAGService = Depends(get_rag_service),
    config_data: ConfigData = Depends(get_config_data),
):
    """Chạy pipeline RAG streaming theo contract V2.

    Args:
        body: Payload câu hỏi và mode.
        service: Service RAG dùng chung.
        config_data: Cấu hình runtime.

    Returns:
        StreamingResponse: SSE camelCase.
    """
    return _stream_response_v2(service=service, body=body, config_data=config_data)


@router.post(
    "/qa/sync",
    response_model=ApiResponse[QaSyncResult],
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="QA sync V2 (auth, lưu DB + JSON run store)",
)
def question_answering_sync_v2(
    body: QaSyncRequest,
    service: LegalRAGService | LegalRAGAdapterService = Depends(get_rag_service),
    config_data: ConfigData = Depends(get_config_data),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> SuccessResponse[QaSyncResult]:
    """Chạy pipeline RAG sync và lưu lịch sử theo contract V2.

    Args:
        body: Payload câu hỏi, mode và conversationId.
        service: Service RAG dùng chung.
        config_data: Cấu hình runtime.
        session: Session DB.
        current_user: User đã xác thực.

    Returns:
        SuccessResponse[QaSyncResult]: Envelope thành công với kết quả QA sync.
    """
    result = service.run_pipeline_sync_persisted(
        input=body.input,
        config_data=config_data,
        mode=body.mode,
        session=session,
        user_id=current_user.user_id,
        conversation_id=body.conversation_id,
    )
    return success(QaSyncResult(**result), message="Trả lời thành công")


@router.post(
    "/qa/conversations",
    response_model=SuccessResponse[RagConversationResponse],
    status_code=201,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Tạo hội thoại RAG mới",
)
def create_conversation(
    body: QaConversationCreateRequest = Body(default=QaConversationCreateRequest()),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[RagConversationResponse]:
    """Tạo hội thoại RAG mới cho người dùng hiện tại.

    Args:
        body: Thông tin khởi tạo hội thoại.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[RagConversationResponse]: Envelope thành công với hội thoại đã tạo.
    """
    conversation = conversation_service.create_conversation(
        session=session,
        user_id=current_user.user_id,
        title=body.title,
        mode=body.mode,
    )
    return success(
        conversation,
        message="Tạo hội thoại thành công",
        status_code=201,
    )


@router.get(
    "/qa/conversations",
    response_model=PaginatedResponse[RagConversationResponse],
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Danh sách hội thoại RAG của người dùng",
)
def list_conversations(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> PaginatedResponse[RagConversationResponse]:
    """Lấy danh sách hội thoại RAG của user hiện tại.

    Args:
        page: Trang hiện tại.
        limit: Số bản ghi mỗi trang.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        PaginatedResponse[RagConversationResponse]: Envelope phân trang danh sách hội thoại.
    """
    items, total = conversation_service.list_conversations(
        session=session,
        user_id=current_user.user_id,
        page=page,
        limit=limit,
    )
    return paginated_response(result=items, total=total, page=page, limit=limit)


@router.get(
    "/qa/conversations/{conversation_id}/messages",
    response_model=PaginatedResponse[RagMessageResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Danh sách tin nhắn trong hội thoại RAG",
)
def list_conversation_messages(
    conversation_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> PaginatedResponse[RagMessageResponse]:
    """Lấy danh sách tin nhắn của hội thoại theo owner.

    Args:
        conversation_id: ID hội thoại.
        page: Trang hiện tại.
        limit: Số bản ghi mỗi trang.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        PaginatedResponse[RagMessageResponse]: Envelope phân trang danh sách tin nhắn.
    """
    items, total = conversation_service.list_messages(
        session=session,
        conversation_id=conversation_id,
        user_id=current_user.user_id,
        page=page,
        limit=limit,
    )
    return paginated_response(result=items, total=total, page=page, limit=limit)


@router.get(
    "/qa/conversations/{conversation_id}/runs",
    response_model=PaginatedResponse[QaRunSummaryResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Danh sách run của hội thoại RAG",
)
def list_conversation_runs(
    conversation_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> PaginatedResponse[QaRunSummaryResponse]:
    """Lấy danh sách run của hội thoại theo quyền owner hoặc admin.

    Args:
        conversation_id: ID hội thoại.
        page: Trang hiện tại.
        limit: Số bản ghi mỗi trang.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        PaginatedResponse[QaRunSummaryResponse]: Danh sách run phân trang.
    """
    items, total = conversation_service.list_runs(
        session=session,
        conversation_id=conversation_id,
        user_id=current_user.user_id,
        role=current_user.role,
        page=page,
        limit=limit,
    )
    return paginated_response(result=items, total=total, page=page, limit=limit)


@router.get(
    "/qa/runs/{run_code}",
    response_model=ApiResponse[QaRunDetailResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Chi tiết một run RAG",
)
def get_run_detail(
    run_code: str,
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[QaRunDetailResponse]:
    """Lấy chi tiết run kèm steps cho owner hoặc admin.

    Args:
        run_code: Mã run cần xem.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[QaRunDetailResponse]: Chi tiết run.
    """
    detail = conversation_service.get_run_detail(
        session=session,
        run_code=run_code,
        user_id=current_user.user_id,
        role=current_user.role,
    )
    return success(detail, message="Lấy chi tiết run thành công")


@router.put(
    "/qa/messages/{message_id}/feedback",
    response_model=ApiResponse[QaFeedbackResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Tạo hoặc cập nhật feedback cho câu trả lời assistant",
)
def upsert_message_feedback(
    message_id: uuid.UUID,
    body: QaFeedbackUpsertRequest,
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[QaFeedbackResponse]:
    """Lưu đánh giá 👍/👎 của owner cho một tin nhắn assistant.

    Args:
        message_id: ID tin nhắn assistant.
        body: Dữ liệu feedback gồm rating, lý do và comment.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[QaFeedbackResponse]: Feedback đã lưu.
    """
    feedback = conversation_service.upsert_message_feedback(
        session=session,
        message_id=message_id,
        user_id=current_user.user_id,
        payload=body,
    )
    return success(feedback, message="Lưu feedback thành công")


@router.delete(
    "/qa/messages/{message_id}/feedback",
    response_model=SuccessResponse[None],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Xóa feedback của owner cho câu trả lời assistant",
)
def delete_message_feedback(
    message_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[None]:
    """Xóa feedback của owner cho một tin nhắn assistant.

    Args:
        message_id: ID tin nhắn assistant.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[None]: Envelope thành công với result null.
    """
    conversation_service.delete_message_feedback(
        session=session,
        message_id=message_id,
        user_id=current_user.user_id,
    )
    return success(None, message="Xóa feedback thành công")


@router.get(
    "/qa/admin/runs",
    response_model=PaginatedResponse[QaAdminRunSummaryResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Danh sách run toàn hệ thống cho admin",
)
def list_admin_runs(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    mode: Literal["content", "scenario"] | None = Query(default=None),
    status: Literal["success", "failed", "running"] | None = Query(default=None),
    user: str | None = Query(default=None),
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> PaginatedResponse[QaAdminRunSummaryResponse]:
    """Lấy danh sách run toàn hệ thống kèm bộ lọc cho admin.

    Args:
        page: Trang hiện tại.
        limit: Số bản ghi mỗi trang.
        mode: Lọc theo mode.
        status: Lọc theo trạng thái run.
        user: Lọc theo email/username/họ tên người dùng.
        from_date: Ngày bắt đầu.
        to_date: Ngày kết thúc.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        PaginatedResponse[QaAdminRunSummaryResponse]: Danh sách run phân trang.
    """
    items, total = conversation_service.list_admin_runs(
        session=session,
        role=current_user.role,
        page=page,
        limit=limit,
        mode=mode,
        status=status,
        user=user,
        from_date=from_date,
        to_date=to_date,
    )
    return paginated_response(result=items, total=total, page=page, limit=limit)


@router.get(
    "/qa/admin/stats",
    response_model=ApiResponse[QaAdminStatsResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Thống kê run QA cho admin",
)
def get_admin_stats(
    days: int = Query(default=7, ge=1, le=90),
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[QaAdminStatsResponse]:
    """Lấy số liệu thống kê run và feedback QA cho dashboard admin.

    Args:
        days: Số ngày lấy xu hướng gần nhất.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[QaAdminStatsResponse]: Số liệu thống kê run và feedback.
    """
    stats = conversation_service.get_admin_stats(
        session=session,
        role=current_user.role,
        days=days,
    )
    return success(stats, message="Lấy thống kê run thành công")


@router.patch(
    "/qa/conversations/{conversation_id}",
    response_model=ApiResponse[RagConversationResponse],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Đổi tên hội thoại RAG",
)
def update_conversation(
    conversation_id: uuid.UUID,
    body: QaConversationUpdateRequest,
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[RagConversationResponse]:
    """Đổi tên hội thoại RAG của người dùng hiện tại.

    Args:
        conversation_id: ID hội thoại.
        body: Dữ liệu đổi tên hội thoại.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[RagConversationResponse]: Envelope thành công với hội thoại đã cập nhật.
    """
    conversation = conversation_service.rename_conversation(
        session=session,
        conversation_id=conversation_id,
        user_id=current_user.user_id,
        title=body.title,
    )
    return success(conversation, message="Cập nhật hội thoại thành công")


@router.delete(
    "/qa/conversations/{conversation_id}",
    response_model=SuccessResponse[None],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Xóa mềm hội thoại RAG",
)
def delete_conversation(
    conversation_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: AuthenticatedUser = Depends(get_current_user),
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> SuccessResponse[None]:
    """Xóa mềm hội thoại RAG của user hiện tại.

    Args:
        conversation_id: ID hội thoại.
        session: Session DB.
        current_user: User đã xác thực.
        conversation_service: Service nghiệp vụ hội thoại.

    Returns:
        SuccessResponse[None]: Envelope thành công với result null.
    """
    conversation_service.delete_conversation(
        session=session,
        conversation_id=conversation_id,
        user_id=current_user.user_id,
    )
    return success(None, message="Xóa hội thoại thành công")
