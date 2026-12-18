"""Quản lý kết nối PostgreSQL và session SQLAlchemy cho RAG."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.common.setting_config import Settings, get_settings
from src.utils.logger import setup_logger

logger = setup_logger("rag_db", "rag_db.log")


def create_db_engine(settings: Settings | None = None) -> Engine:
    """Tạo SQLAlchemy engine từ cấu hình ứng dụng.

    Args:
        settings: Cấu hình ứng dụng. Nếu None sẽ lấy từ ``get_settings()``.

    Returns:
        Engine: SQLAlchemy engine đã cấu hình.
    """
    resolved_settings = settings or get_settings()
    logger.info(
        "Khởi tạo PostgreSQL engine tới %s:%s/%s",
        resolved_settings.db_host,
        resolved_settings.db_port,
        resolved_settings.db_name,
    )
    return create_engine(
        resolved_settings.database_url,
        pool_pre_ping=True,
        future=True,
    )


def create_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    """Tạo session factory cho SQLAlchemy.

    Args:
        settings: Cấu hình ứng dụng.

    Returns:
        sessionmaker[Session]: Factory tạo session.
    """
    engine = create_db_engine(settings=settings)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db_session(
    session_factory: sessionmaker[Session],
) -> Generator[Session, None, None]:
    """Cung cấp session DB theo pattern dependency FastAPI.

    Args:
        session_factory: Factory tạo session.

    Yields:
        Session: Session SQLAlchemy đang mở.
    """
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
