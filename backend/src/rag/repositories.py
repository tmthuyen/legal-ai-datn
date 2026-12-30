"""Repository thao tác dữ liệu RAG trên PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from src.rag.model_db import (
    AppUser,
    RagConversation,
    RagMessage,
    RagMessageFeedback,
    RagRun,
    RagRunStep,
)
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

    def list_runs(
        self,
        conversation_id: uuid.UUID,
        page: int,
        limit: int,
    ) -> tuple[list[RagRun], int]:
        """Lấy danh sách run của hội thoại có phân trang.

        Args:
            conversation_id: ID hội thoại.
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.

        Returns:
            tuple[list[RagRun], int]: Danh sách run và tổng số bản ghi.
        """
        base_filters = (RagRun.conversation_id == conversation_id,)
        count_stmt = select(func.count()).select_from(RagRun).where(*base_filters)
        total = int(self.session.execute(count_stmt).scalar_one() or 0)

        stmt = (
            select(RagRun)
            .where(*base_filters)
            .order_by(RagRun.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        items = list(self.session.execute(stmt).scalars().all())
        return items, total

    def list_admin_runs(
        self,
        page: int,
        limit: int,
        mode: Optional[str] = None,
        status: Optional[str] = None,
        user: Optional[str] = None,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
    ) -> tuple[
        list[
            tuple[
                RagRun,
                Optional[uuid.UUID],
                Optional[str],
                Optional[str],
                Optional[str],
            ]
        ],
        int,
    ]:
        """Lấy danh sách run toàn hệ thống kèm thông tin user sở hữu hội thoại.

        Args:
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.
            mode: Lọc theo mode nếu có.
            status: Lọc theo trạng thái nếu có.
            user: Lọc theo email/username/họ tên nếu có.
            from_date: Ngày bắt đầu (UTC, inclusive).
            to_date: Ngày kết thúc (UTC, inclusive).

        Returns:
            tuple[list[tuple], int]: Danh sách run kèm thông tin user và tổng số bản ghi.
        """
        filters = []
        if mode:
            filters.append(RagRun.mode == mode)
        if status:
            filters.append(RagRun.status == status)
        if user and user.strip():
            pattern = f"%{user.strip()}%"
            filters.append(
                or_(
                    AppUser.email.ilike(pattern),
                    AppUser.username.ilike(pattern),
                    AppUser.full_name.ilike(pattern),
                )
            )
        if from_date is not None:
            start_dt = datetime.combine(from_date, time.min, tzinfo=timezone.utc)
            filters.append(RagRun.created_at >= start_dt)
        if to_date is not None:
            end_dt = datetime.combine(
                to_date + timedelta(days=1), time.min, tzinfo=timezone.utc
            )
            filters.append(RagRun.created_at < end_dt)

        base_stmt = (
            select(
                RagRun,
                RagConversation.user_id,
                AppUser.email,
                AppUser.username,
                AppUser.full_name,
            )
            .select_from(RagRun)
            .outerjoin(
                RagConversation,
                RagRun.conversation_id == RagConversation.id,
            )
            .outerjoin(
                AppUser,
                RagConversation.user_id == AppUser.id,
            )
        )
        count_stmt = (
            select(func.count(RagRun.id))
            .select_from(RagRun)
            .outerjoin(
                RagConversation,
                RagRun.conversation_id == RagConversation.id,
            )
            .outerjoin(
                AppUser,
                RagConversation.user_id == AppUser.id,
            )
        )
        if filters:
            base_stmt = base_stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = int(self.session.execute(count_stmt).scalar_one() or 0)
        stmt = (
            base_stmt.order_by(RagRun.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        rows = list(self.session.execute(stmt).all())
        return [(row[0], row[1], row[2], row[3], row[4]) for row in rows], total

    def get_admin_run_stats(self) -> dict[str, Any]:
        """Tính các số liệu thống kê run toàn hệ thống.

        Returns:
            dict[str, Any]: Các giá trị thống kê thô từ PostgreSQL.
        """
        total_runs = int(
            self.session.execute(select(func.count(RagRun.id))).scalar_one() or 0
        )

        status_rows = self.session.execute(
            select(RagRun.status, func.count(RagRun.id)).group_by(RagRun.status)
        ).all()
        status_counts = {str(row[0]): int(row[1] or 0) for row in status_rows}

        mode_rows = self.session.execute(
            select(RagRun.mode, func.count(RagRun.id)).group_by(RagRun.mode)
        ).all()
        mode_counts = {str(row[0]): int(row[1] or 0) for row in mode_rows}

        avg_latency = self.session.execute(
            select(func.avg(RagRun.latency_ms)).where(RagRun.latency_ms.is_not(None))
        ).scalar_one()

        runs_with_verification = int(
            self.session.execute(
                select(func.count(func.distinct(RagRunStep.run_id))).where(
                    RagRunStep.step_name == "verification"
                )
            ).scalar_one()
            or 0
        )

        missing_expr = RagRunStep.output_data["missing_facts"]
        runs_with_missing_facts = int(
            self.session.execute(
                select(func.count(func.distinct(RagRunStep.run_id))).where(
                    RagRunStep.step_name == "fact_extraction",
                    func.jsonb_typeof(missing_expr) == "array",
                    func.jsonb_array_length(missing_expr) > 0,
                )
            ).scalar_one()
            or 0
        )

        return {
            "total_runs": total_runs,
            "status_counts": status_counts,
            "mode_counts": mode_counts,
            "avg_latency_ms": float(avg_latency) if avg_latency is not None else None,
            "runs_with_verification": runs_with_verification,
            "runs_with_missing_facts": runs_with_missing_facts,
        }

    def get_daily_run_counts(self, days: int) -> dict[str, dict[str, int]]:
        """Đếm run theo ngày và trạng thái trong số ngày gần nhất.

        Args:
            days: Số ngày cần lấy (bao gồm hôm nay).

        Returns:
            dict[str, dict[str, int]]: Map ngày ISO sang tổng/thành công/thất bại.
        """
        end_date = utc_now().date()
        start_date = end_date - timedelta(days=days - 1)
        start_dt = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        day_expr = func.date(RagRun.created_at)
        rows = self.session.execute(
            select(day_expr, RagRun.status, func.count(RagRun.id))
            .where(RagRun.created_at >= start_dt)
            .group_by(day_expr, RagRun.status)
        ).all()
        result: dict[str, dict[str, int]] = {}
        for raw_date, status, count in rows:
            day_key = str(raw_date)
            bucket = result.setdefault(
                day_key,
                {"total": 0, "success": 0, "failed": 0},
            )
            value = int(count or 0)
            bucket["total"] += value
            if str(status) == "success":
                bucket["success"] += value
            elif str(status) == "failed":
                bucket["failed"] += value
        return result

    def get_feedback_stats(self) -> dict[str, Any]:
        """Tính số liệu tổng hợp feedback toàn hệ thống.

        Returns:
            dict[str, Any]: Tổng up/down và số lượng theo lý do.
        """
        rating_rows = self.session.execute(
            select(
                RagMessageFeedback.rating, func.count(RagMessageFeedback.id)
            ).group_by(RagMessageFeedback.rating)
        ).all()
        rating_counts = {str(row[0]): int(row[1] or 0) for row in rating_rows}

        reason_rows = self.session.execute(
            select(RagMessageFeedback.reason, func.count(RagMessageFeedback.id))
            .where(RagMessageFeedback.reason.is_not(None))
            .group_by(RagMessageFeedback.reason)
        ).all()
        reason_counts = {str(row[0]): int(row[1] or 0) for row in reason_rows}
        return {
            "rating_counts": rating_counts,
            "reason_counts": reason_counts,
        }

    def get_daily_feedback_counts(self, days: int) -> dict[str, dict[str, int]]:
        """Đếm feedback theo ngày và rating trong số ngày gần nhất.

        Args:
            days: Số ngày cần lấy (bao gồm hôm nay).

        Returns:
            dict[str, dict[str, int]]: Map ngày ISO sang số lượng up/down.
        """
        end_date = utc_now().date()
        start_date = end_date - timedelta(days=days - 1)
        start_dt = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        day_expr = func.date(RagMessageFeedback.created_at)
        rows = self.session.execute(
            select(
                day_expr, RagMessageFeedback.rating, func.count(RagMessageFeedback.id)
            )
            .where(RagMessageFeedback.created_at >= start_dt)
            .group_by(day_expr, RagMessageFeedback.rating)
        ).all()
        result: dict[str, dict[str, int]] = {}
        for raw_date, rating, count in rows:
            day_key = str(raw_date)
            bucket = result.setdefault(day_key, {"up": 0, "down": 0})
            value = int(count or 0)
            if str(rating) == "up":
                bucket["up"] += value
            elif str(rating) == "down":
                bucket["down"] += value
        return result

    def get_run_by_code(self, run_code: str) -> RagRun | None:
        """Lấy chi tiết run kèm các step theo run_code.

        Args:
            run_code: Mã run duy nhất.

        Returns:
            RagRun | None: Run kèm steps nếu tồn tại.
        """
        stmt = (
            select(RagRun)
            .options(selectinload(RagRun.steps))
            .where(RagRun.run_code == run_code)
        )
        return self.session.execute(stmt).scalar_one_or_none()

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

    def get_assistant_message_for_owner(
        self,
        message_id: str | uuid.UUID,
        user_id: str | uuid.UUID,
    ) -> RagMessage | None:
        """Lấy tin nhắn assistant thuộc hội thoại của owner.

        Args:
            message_id: ID tin nhắn.
            user_id: ID người dùng sở hữu hội thoại.

        Returns:
            RagMessage | None: Tin nhắn assistant nếu hợp lệ và thuộc owner.
        """
        message_uuid = (
            message_id
            if isinstance(message_id, uuid.UUID)
            else parse_uuid(value=message_id, field_name="message_id")
        )
        user_uuid = (
            user_id
            if isinstance(user_id, uuid.UUID)
            else parse_uuid(value=user_id, field_name="user_id")
        )
        stmt = (
            select(RagMessage)
            .join(RagConversation, RagMessage.conversation_id == RagConversation.id)
            .where(
                RagMessage.id == message_uuid,
                RagMessage.sender == "assistant",
                RagConversation.user_id == user_uuid,
                RagConversation.deleted_at.is_(None),
            )
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def get_feedback_by_user_message(
        self,
        user_id: str | uuid.UUID,
        message_id: str | uuid.UUID,
    ) -> RagMessageFeedback | None:
        """Lấy feedback của một user cho một message.

        Args:
            user_id: ID người dùng.
            message_id: ID tin nhắn.

        Returns:
            RagMessageFeedback | None: Feedback nếu đã tồn tại.
        """
        user_uuid = (
            user_id
            if isinstance(user_id, uuid.UUID)
            else parse_uuid(value=user_id, field_name="user_id")
        )
        message_uuid = (
            message_id
            if isinstance(message_id, uuid.UUID)
            else parse_uuid(value=message_id, field_name="message_id")
        )
        stmt = select(RagMessageFeedback).where(
            RagMessageFeedback.user_id == user_uuid,
            RagMessageFeedback.message_id == message_uuid,
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def upsert_message_feedback(
        self,
        user_id: str | uuid.UUID,
        conversation_id: uuid.UUID,
        message_id: uuid.UUID,
        rating: str,
        reason: Optional[str],
        comment: Optional[str],
    ) -> RagMessageFeedback:
        """Tạo mới hoặc cập nhật feedback cho một message.

        Args:
            user_id: ID người dùng.
            conversation_id: ID hội thoại.
            message_id: ID tin nhắn assistant.
            rating: Đánh giá `up` hoặc `down`.
            reason: Lý do khi đánh giá `down`.
            comment: Bình luận tùy chọn.

        Returns:
            RagMessageFeedback: Bản ghi feedback sau khi lưu.
        """
        user_uuid = (
            user_id
            if isinstance(user_id, uuid.UUID)
            else parse_uuid(value=user_id, field_name="user_id")
        )
        existing = self.get_feedback_by_user_message(
            user_id=user_uuid,
            message_id=message_id,
        )
        now = utc_now()
        if existing is None:
            feedback = RagMessageFeedback(
                user_id=user_uuid,
                conversation_id=conversation_id,
                message_id=message_id,
                rating=rating,
                reason=reason,
                comment=comment,
                updated_at=now,
            )
            self.session.add(feedback)
            self.session.flush()
            return feedback
        existing.rating = rating
        existing.reason = reason
        existing.comment = comment
        existing.updated_at = now
        self.session.add(existing)
        self.session.flush()
        return existing

    def delete_message_feedback(
        self,
        user_id: str | uuid.UUID,
        message_id: str | uuid.UUID,
    ) -> bool:
        """Xóa feedback của user cho message nếu tồn tại.

        Args:
            user_id: ID người dùng.
            message_id: ID tin nhắn.

        Returns:
            bool: True nếu đã xóa bản ghi, False nếu không có feedback.
        """
        existing = self.get_feedback_by_user_message(
            user_id=user_id,
            message_id=message_id,
        )
        if existing is None:
            return False
        self.session.delete(existing)
        self.session.flush()
        return True

    def get_feedback_map_by_message_ids(
        self,
        user_id: str | uuid.UUID,
        message_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, RagMessageFeedback]:
        """Lấy feedback của user cho danh sách message.

        Args:
            user_id: ID người dùng.
            message_ids: Danh sách ID message assistant.

        Returns:
            dict[uuid.UUID, RagMessageFeedback]: Map message_id sang feedback.
        """
        if not message_ids:
            return {}
        user_uuid = (
            user_id
            if isinstance(user_id, uuid.UUID)
            else parse_uuid(value=user_id, field_name="user_id")
        )
        stmt = select(RagMessageFeedback).where(
            RagMessageFeedback.user_id == user_uuid,
            RagMessageFeedback.message_id.in_(message_ids),
        )
        rows = self.session.execute(stmt).scalars().all()
        return {row.message_id: row for row in rows}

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
