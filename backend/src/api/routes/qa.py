"""
qa.py
Route truy vấn pipeline QA.
"""

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from src.api.api_schemas import (
    ConfigData,
    ErrorResponse,
    QuestionAnsweringRequest,
    QuestionAnsweringResult,
    SuccessResponse,
)
from src.api.dependencies import get_config_data, get_rag_service
from src.api.responses import success
from src.rag.rag_service import LegalRAGService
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
    """Tạo StreamingResponse cho pipeline RAG.

    Args:
        service: Service RAG dùng chung.
        body: Payload câu hỏi và mode.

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

    Returns:
        StreamingResponse: SSE gồm meta, step, delta, done hoặc error.
    """
    return _stream_response(service=service, body=body, config_data=config_data)


@router.post(
    "/qa/ask/sync",
    response_model=SuccessResponse[QuestionAnsweringResult],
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
        SuccessResponse bọc `QuestionAnsweringResult` gồm câu trả lời, căn cứ
        pháp luật, văn bản liên quan, trích dẫn và thời gian xử lý.
    """
    result = service.run_pipeline_sync(
        input=body.input,
        mode=body.mode,
        config_data=config_data,
    )
    return success(QuestionAnsweringResult(**result), message="Trả lời thành công")
