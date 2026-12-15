"""
retrieval.py
Route truy vấn pipeline Retrieval V1.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.api.api_schemas import (
    ApiResponse,
    ConfigData,
    ErrorResponse,
    HybridGraphResult,
    RetrievalRequest,
    RetrievalResult,
    SuccessResponse,
)
from src.api.dependencies import get_config_data, get_retrieval_service
from src.api.responses import success
from src.retrieval.retrieval_service import RetrievalService

router = APIRouter(tags=["retrieval"])


# @router.post(
#     "/retrieval",
#     response_model=ApiResponse[RetrievalResult],
#     responses={
#         400: {"model": ErrorResponse},
#         422: {"model": ErrorResponse},
#         500: {"model": ErrorResponse},
#     },
#     summary="Truy vấn Retrieval (GraphRAG)",
# )
# def retrieval(
#     payload: RetrievalRequest,
#     service: RetrievalService = Depends(get_retrieval_service),
# ) -> SuccessResponse[RetrievalResult]:
#     """Chạy pipeline Retrieval V1 cho một câu hỏi và trả kết quả 6 key.

#     Args:
#         payload: Câu hỏi truy vấn của người dùng.
#         service: Service Retrieval dùng chung được inject từ app state.

#     Returns:
#         SuccessResponse bọc `RetrievalResult` gồm input, phân cấp parse được,
#         node liên quan, văn bản liên quan và quan hệ giữa các node.
#     """
#     result = service.retrieve(query_text=payload.query_text)
#     return success(RetrievalResult(**result), message="Truy vấn thành công")


@router.get(
    "/retrieval/hybrid-graph",
    response_model=ApiResponse[HybridGraphResult],
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Truy vấn Hybrid Search + Graph Traverse (không dùng LLM)",
)
def retrieval_hybrid_graph(
    payload: Annotated[RetrievalRequest, Query()],
    service: RetrievalService = Depends(get_retrieval_service),
    config_data: ConfigData = Depends(get_config_data),
) -> SuccessResponse[HybridGraphResult]:
    """Chạy Hybrid Search, mở rộng đồ thị Graph rồi rerank lại sau bước flat.

    Args:
        payload: Câu hỏi truy vấn của người dùng.
        config_data: Dữ liệu cấu hình.
        service: Service Retrieval dùng chung được inject từ app state.

    Returns:
        SuccessResponse bọc `HybridGraphResult` gồm input, node luật liên quan,
        văn bản gốc và `reranked_laws` đã xếp hạng sau flat.
    """
    top_k = payload.top_k or config_data.retrieval_top_k
    if config_data.rerank_stage == "stage1":
        result = service.retrieve_hybrid_and_graph(
            query_text=payload.input,
            top_k=top_k,
            config_data=config_data,
        )
    else:
        result = service.retrieve_hybrid_graph_and_rerank(
            query_text=payload.input,
            top_k=top_k,
            config_data=config_data,
        )
    return success(HybridGraphResult(**result), message="Truy vấn thành công")
