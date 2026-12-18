"""Xác thực JWT access token cho FastAPI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import jwt

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.utils.logger import setup_logger

logger = setup_logger("security", "security.log")

ALLOWED_ROLES = {"user", "admin"}


@dataclass(frozen=True)
class AuthenticatedUser:
    """Thông tin người dùng đã xác thực từ JWT access token."""

    user_id: str
    role: str


def _unauthorized(message: str = "Không có quyền xác thực") -> CustomException:
    """Tạo lỗi 401 cho trường hợp token không hợp lệ.

    Args:
        message: Thông báo lỗi.

    Returns:
        CustomException: Lỗi có status code 401.
    """
    return CustomException(
        message=message,
        status_code=401,
        error_code="UNAUTHORIZED",
    )


def decode_access_token(
    token: str,
    settings: Settings | None = None,
) -> AuthenticatedUser:
    """Giải mã và xác thực JWT access token.

    Args:
        token: Chuỗi JWT bearer token.
        settings: Cấu hình ứng dụng.

    Returns:
        AuthenticatedUser: Thông tin user đã xác thực.

    Raises:
        CustomException: Khi token thiếu/sai/hết hạn/không đúng claims.
    """
    resolved_settings = settings or get_settings()
    secret = resolved_settings.jwt_secret
    if not secret:
        logger.error("JWT_SECRET chưa được cấu hình")
        raise _unauthorized("Thiếu cấu hình xác thực")

    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["sub", "user_id", "role", "token_type", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Access token đã hết hạn") from exc
    except jwt.InvalidTokenError as exc:
        logger.warning("JWT không hợp lệ: %s", exc)
        raise _unauthorized("Access token không hợp lệ") from exc

    token_type = payload.get("token_type")
    if token_type != "access":
        raise _unauthorized("Token không phải access token")

    sub = payload.get("sub")
    user_id = payload.get("user_id")
    role = payload.get("role")

    if not isinstance(sub, str) or not isinstance(user_id, str):
        raise _unauthorized("Token thiếu thông tin người dùng")
    if sub != user_id:
        raise _unauthorized("Token không hợp lệ")
    if role not in ALLOWED_ROLES:
        raise _unauthorized("Token không hợp lệ")

    return AuthenticatedUser(user_id=user_id, role=str(role))
