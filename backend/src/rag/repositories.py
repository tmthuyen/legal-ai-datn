"""Repository thao tác dữ liệu RAG trên PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from src.rag.model_db import RagConversation, RagMessage, RagRun, RagRunStep
from src.utils.logger import setup_logger

logger = setup_logger("rag_repositories", "rag_repositories.log")


def utc_now() -> datetime:
    """Lấy thời điểm UTC hiện tại.

    Returns:
        datetime: Thời điểm UTC có timezone.
    """
    return datetime.now(timezone.utc)


def parse_uuid(value: str, field_name: str = "id") -> uuid.UUID:
    """Parse chuỗi UUID và ném lỗi rõ ràng khi không hợp lệ.

    Args:
        value: Chuỗi UUID.
        field_name: Tên trường dùng cho thông báo lỗi.

    Returns:
        uuid.UUID: UUID hợp lệ.

    Raises:
        ValueError: Khi chuỗi không phải UUID hợp lệ.
    """
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{field_name} không hợp lệ") from exc


class RagRepository:
    """Repository gom các thao tác DB cho hội thoại, tin nhắn, run và step."""

    def __init__(self, session: Session) -> None:
        """Khởi tạo repository với SQLAlchemy session.

        Args:
            session: Session SQLAlchemy đang hoạt động.
        """
        self.session = session

    def create_conversation(
        self,
        user_id: str,
        mode: str = "content",
        title: str = "Cuộc trò chuyện mới",
    ) -> RagConversation:
        """Tạo hội thoại mới.

        Args:
            user_id: ID người dùng sở hữu.
            mode: Chế độ hội thoại.
            title: Tiêu đề hội thoại.

        Returns:
            RagConversation: Bản ghi hội thoại đã tạo.
        """
        conversation = RagConversation(
            user_id=parse_uuid(user_id, "user_id"),
            mode=mode,
            title=title,
        )
        self.session.add(conversation)
        self.session.flush()
        return conversation

    def get_conversation(
        self,
        conversation_id: str | uuid.UUID,
    ) -> RagConversation | None:
        """Lấy hội thoại theo ID (không lọc owner).

        Args:
            conversation_id: ID hội thoại.

        Returns:
            RagConversation | None: Hội thoại nếu tồn tại.
        """
        conv_id = (
            conversation_id
            if isinstance(conversation_id, uuid.UUID)
            else parse_uuid(value=conversation_id, field_name="conversation_id")
        )
        stmt = select(RagConversation).where(
            RagConversation.id == conv_id,
            RagConversation.deleted_at.is_(None),
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def list_conversations(
        self,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[RagConversation], int]:
        """Lấy danh sách hội thoại của user có phân trang.

        Args:
            user_id: ID người dùng.
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.

        Returns:
            tuple[list[RagConversation], int]: Danh sách hội thoại và tổng số bản ghi.
        """
        user_uuid = parse_uuid(user_id, "user_id")
        base_filters = (
            RagConversation.user_id == user_uuid,
            RagConversation.deleted_at.is_(None),
        )
        count_stmt = (
            select(func.count()).select_from(RagConversation).where(*base_filters)
        )
        total = int(self.session.execute(count_stmt).scalar_one() or 0)

        stmt = (
            select(RagConversation)
            .where(*base_filters)
            .order_by(RagConversation.updated_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        items = list(self.session.execute(stmt).scalars().all())
        return items, total

    def soft_delete_conversation(self, conversation: RagConversation) -> None:
        """Soft delete hội thoại.

        Args:
            conversation: Bản ghi hội thoại cần xóa.
        """
        conversation.deleted_at = utc_now()
        self.session.add(conversation)
        self.session.flush()

    def update_conversation_title(
        self,
        conversation: RagConversation,
        title: str,
    ) -> RagConversation:
        """Cập nhật tiêu đề hội thoại đang hoạt động.

        Args:
            conversation: Bản ghi hội thoại cần cập nhật.
            title: Tiêu đề mới đã được chuẩn hóa.

        Returns:
            RagConversation: Hội thoại sau khi cập nhật.
        """
        conversation.title = title
        conversation.updated_at = utc_now()
        self.session.add(conversation)
        self.session.flush()
        return conversation

    def list_messages(
        self,
        conversation_id: uuid.UUID,
        page: int,
        limit: int,
    ) -> tuple[list[RagMessage], int]:
        """Lấy danh sách tin nhắn của hội thoại có phân trang.

        Args:
            conversation_id: ID hội thoại.
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.

        Returns:
            tuple[list[RagMessage], int]: Danh sách tin nhắn và tổng số bản ghi.
        """
        base_filters = (RagMessage.conversation_id == conversation_id,)
        count_stmt = select(func.count()).select_from(RagMessage).where(*base_filters)
        total = int(self.session.execute(count_stmt).scalar_one() or 0)

        stmt = (
            select(RagMessage)
            .where(*base_filters)
            .order_by(RagMessage.created_at.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        items = list(self.session.execute(stmt).scalars().all())
        return items, total

    def create_message(
        self,
        conversation_id: uuid.UUID,
        sender: str,
        content: str,
        citations: Optional[list[dict[str, Any]]] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> RagMessage:
        """Tạo tin nhắn mới.

        Args:
            conversation_id: ID hội thoại.
            sender: Người gửi (`user` hoặc `assistant`).
            content: Nội dung tin nhắn.
            citations: Danh sách trích dẫn (assistant).
            metadata: Metadata bổ sung.

        Returns:
            RagMessage: Tin nhắn đã tạo.
        """
        message = RagMessage(
            conversation_id=conversation_id,
            sender=sender,
            content=content,
            citations=citations,
            message_metadata=metadata,
        )
        self.session.add(message)
        self.session.flush()
        return message

    def create_run(
        self,
        run_code: str,
        conversation_id: Optional[uuid.UUID],
        mode: str,
        input_text: str,
        config_snapshot: Optional[dict[str, Any]] = None,
    ) -> RagRun:
        """Tạo bản ghi run ở trạng thái running.

        Args:
            run_code: Mã run duy nhất.
            conversation_id: ID hội thoại liên quan.
            mode: Chế độ chạy.
            input_text: Câu hỏi đầu vào.
            config_snapshot: Snapshot cấu hình.

        Returns:
            RagRun: Run đã tạo.
        """
        run = RagRun(
            run_code=run_code,
            conversation_id=conversation_id,
            mode=mode,
            status="running",
            input_text=input_text,
            config_snapshot=config_snapshot,
        )
        self.session.add(run)
        self.session.flush()
        return run

    def add_run_step(
        self,
        run_id: uuid.UUID,
        step_name: str,
        step_order: int,
        status: str,
        input_data: Optional[dict[str, Any]] = None,
        output_data: Optional[dict[str, Any]] = None,
        stats: Optional[dict[str, Any]] = None,
        latency_ms: Optional[float] = None,
        error_message: Optional[str] = None,
    ) -> RagRunStep:
        """Thêm một step cho run.

        Args:
            run_id: ID run.
            step_name: Tên bước.
            step_order: Thứ tự bước.
            status: Trạng thái bước.
            input_data: Dữ liệu đầu vào.
            output_data: Dữ liệu đầu ra.
            stats: Thống kê bước.
            latency_ms: Độ trễ bước.
            error_message: Lỗi nếu có.

        Returns:
            RagRunStep: Step đã tạo.
        """
        step = RagRunStep(
            run_id=run_id,
            step_name=step_name,
            step_order=step_order,
            status=status,
            input_data=input_data,
            output_data=output_data,
            stats=stats,
            latency_ms=latency_ms,
            error_message=error_message,
        )
        self.session.add(step)
        self.session.flush()
        return step

    def finalize_run(
        self,
        run: RagRun,
        status: str,
        answer_text: Optional[str],
        latency_ms: Optional[float],
        error_message: Optional[str],
        user_message_id: Optional[uuid.UUID],
        assistant_message_id: Optional[uuid.UUID],
    ) -> RagRun:
        """Cập nhật trạng thái cuối cho run.

        Args:
            run: Bản ghi run.
            status: Trạng thái cuối.
            answer_text: Câu trả lời cuối.
            latency_ms: Độ trễ tổng.
            error_message: Thông báo lỗi.
            user_message_id: ID tin nhắn user.
            assistant_message_id: ID tin nhắn assistant.

        Returns:
            RagRun: Run đã cập nhật.
        """
        run.status = status
        run.answer_text = answer_text
        run.latency_ms = latency_ms
        run.error_message = error_message
        run.user_message_id = user_message_id
        run.assistant_message_id = assistant_message_id
        run.completed_at = utc_now()
        self.session.add(run)
        self.session.flush()
        return run

    def touch_conversation(self, conversation: RagConversation) -> None:
        """Cập nhật thời gian cập nhật của hội thoại.

        Args:
            conversation: Hội thoại cần cập nhật.
        """
        conversation.updated_at = utc_now()
        self.session.add(conversation)
        self.session.flush()
