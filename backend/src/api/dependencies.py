"""
dependencies.py
Các dependency lấy service dùng chung từ `app.state` cho các route.

Service được khởi tạo một lần trong `lifespan` của server và lưu ở `app.state.services`;
các route chỉ đọc lại, không tự khởi tạo.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.api.api_schemas import ConfigData
from src.common.container import AppServices
from src.common.security import AuthenticatedUser, decode_access_token
from src.common.setting_config import Settings, get_settings
from src.retrieval.retrieval_service import RetrievalService

bearer_scheme = HTTPBearer(auto_error=False)


def get_services(request: Request) -> AppServices:
    """Lấy tập service dùng chung từ app state.

    Args:
        request: Request hiện tại của FastAPI.

    Returns:
        AppServices đã được nạp khi server khởi động.
    """
    return request.app.state.services


def get_retrieval_service(request: Request) -> RetrievalService:
    """Lấy service Retrieval dùng chung từ app state.

    Args:
        request: Request hiện tại của FastAPI.

    Returns:
        RetrievalService dùng chung cho mọi request.
    """
    return get_services(request).retrieval_service


def get_rag_service(request: Request):
    """Lấy service RAG dùng chung từ app state.

    Args:
        request: Request hiện tại của FastAPI.

    Returns:
        RAGService dùng chung cho mọi request.
    """
    return get_services(request).legal_rag_service


def get_conversation_service(request: Request):
    """Lấy service hội thoại dùng chung từ app state.

    Args:
        request: Request hiện tại của FastAPI.

    Returns:
        ConversationService: Service hội thoại dùng chung.
    """
    return get_services(request).conversation_service


def get_config_data(request: Request) -> ConfigData:
    """Lấy cấu hình runtime từ app state.

    Args:
        request: Request hiện tại của FastAPI.

    Returns:
        ConfigData: Cấu hình runtime.
    """
    return request.app.state.config_data


def get_db_session(request: Request) -> Generator[Any, None, None]:
    """Cung cấp SQLAlchemy session cho request.

    Args:
        request: Request hiện tại của FastAPI.

    Yields:
        Session: SQLAlchemy session.
    """
    services = get_services(request)
    session_factory = services.db_session_factory
    if session_factory is None:
        from src.common.custom_exception import CustomException

        raise CustomException(
            message="Dịch vụ cơ sở dữ liệu chưa sẵn sàng",
            status_code=500,
            error_code="DB_NOT_READY",
        )
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Xác thực Bearer access token và trả về thông tin user.

    Args:
        credentials: Bearer token từ header Authorization.
        settings: Cấu hình ứng dụng.

    Returns:
        AuthenticatedUser: Thông tin user đã xác thực.
    """
    from src.common.custom_exception import CustomException

    if credentials is None or not credentials.credentials:
        raise CustomException(
            message="Thiếu access token",
            status_code=401,
            error_code="UNAUTHORIZED",
        )
    if credentials.scheme.lower() != "bearer":
        raise CustomException(
            message="Access token không hợp lệ",
            status_code=401,
            error_code="UNAUTHORIZED",
        )
    return decode_access_token(credentials.credentials, settings=settings)
