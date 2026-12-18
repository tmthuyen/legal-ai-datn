"""
responses.py
Helper dựng envelope phản hồi chuẩn cho tầng API (xem `docs/RULES.md` mục 5).

- `success`: dựng `SuccessResponse` để route trả về.
- `paginated_response`: dựng `PaginatedResponse` để route trả về.
- `error_response`: dựng `JSONResponse` mang `ErrorResponse`, HTTP status = status_code.
"""

from typing import Any, Optional

from fastapi.responses import JSONResponse

from src.api.api_schemas import (
    ErrorResponse,
    PaginatedResponse,
    PaginationMeta,
    SuccessResponse,
)


def success(
    result: Any,
    message: str = "Thành công",
    status_code: int = 200,
) -> SuccessResponse[Any]:
    """Dựng SuccessResponse thành công theo envelope chuẩn.

    Args:
        result: Dữ liệu nghiệp vụ đặt trong trường `result`.
        message: Thông báo thành công.
        status_code: Mã trạng thái (phải bằng HTTP status trả về).

    Returns:
        SuccessResponse[Any]: Envelope thành công với key camelCase.
    """
    return SuccessResponse(
        status_code=status_code,
        message=message,
        result=result,
    )


def paginated_response(
    result: list[Any],
    total: int,
    page: int,
    limit: int,
    message: str = "Lấy danh sách thành công",
    status_code: int = 200,
) -> PaginatedResponse[Any]:
    """Dựng PaginatedResponse phân trang theo envelope chuẩn.

    Args:
        result: Danh sách dữ liệu.
        total: Tổng số bản ghi.
        page: Trang hiện tại.
        limit: Kích thước trang.
        message: Thông báo thành công.
        status_code: Mã trạng thái HTTP.

    Returns:
        PaginatedResponse[Any]: Envelope phân trang camelCase.
    """
    total_pages = (total + limit - 1) // limit if limit > 0 else 0
    return PaginatedResponse(
        status_code=status_code,
        message=message,
        result=result,
        pagination=PaginationMeta(
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        ),
    )


def error_response(
    message: str,
    status_code: int,
    path: str,
    errors: Optional[list[str]] = None,
) -> JSONResponse:
    """Dựng JSONResponse lỗi theo envelope chuẩn.

    Args:
        message: Thông báo lỗi tổng quát.
        status_code: Mã trạng thái (HTTP status sẽ bằng giá trị này).
        path: Đường dẫn request gây lỗi.
        errors: Danh sách mô tả lỗi chi tiết.

    Returns:
        JSONResponse mang ErrorResponse với HTTP status = status_code.
    """
    payload = ErrorResponse(
        status_code=status_code,
        message=message,
        path=path,
        errors=errors or [],
    )
    return JSONResponse(
        status_code=status_code, content=payload.model_dump(by_alias=True)
    )
