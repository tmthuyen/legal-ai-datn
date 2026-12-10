"""
qa.py
Route truy vấn pipeline QA.
"""

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from src.api.api_schemas import (
    ApiResponse,
    ErrorResponse,
    QuestionAnsweringRequest,
    SuccessResponse,
)
from src.api.dependencies import get_rag_service
from src.api.responses import success
from src.rag.rag_service import LegalRAGService

router = APIRouter(tags=["qa"])


def to_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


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
):
    """Chạy pipeline Retrieval V1 cho một câu hỏi và trả kết quả 6 key.

    Args:
        body: Câu hỏi truy vấn của người dùng.
        service: Service RAG dùng chung được inject từ app state.

    Returns:
        SuccessResponse bọc `RetrievalResult` gồm input, phân cấp parse được,
        node liên quan, văn bản liên quan và quan hệ giữa các node.
    """

    def event_stream():
        try:
            for item in service.run_pipeline(input=body.input):
                yield to_sse(item["event"], item["data"])
        except Exception:
            yield to_sse("error", {"message": "Không thể xử lý yêu cầu lúc này."})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # tắt buffer nếu đi qua Nginx
        },
    )
