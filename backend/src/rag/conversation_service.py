"""Service nghiệp vụ cho hội thoại RAG."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from src.api.api_schemas import (
    FEEDBACK_REASON_VALUES,
    QaAdminRunSummaryResponse,
    QaAdminStatsResponse,
    QaDailyFeedbackCount,
    QaDailyRunCount,
    QaFeedbackResponse,
    QaFeedbackUpsertRequest,
    QaRunDetailResponse,
    QaRunStepResponse,
    QaRunSummaryResponse,
    RagConversationResponse,
    RagMessageResponse,
)
from src.common.custom_exception import CustomException
from src.rag.model_db import (
    RagConversation,
    RagMessage,
    RagMessageFeedback,
    RagRun,
    RagRunStep,
)
from src.rag.repositories import RagRepository
from src.utils.logger import setup_logger

logger = setup_logger("conversation_service", "conversation_service.log")

ADMIN_RUN_INPUT_PREVIEW_LENGTH = 160


class ConversationService:
    """Xử lý nghiệp vụ CRUD hội thoại RAG."""

    def create_conversation(
        self,
        session: Session,
        user_id: str,
        title: str | None,
        mode: str,
    ) -> RagConversationResponse:
        """Tạo hội thoại mới cho người dùng.

        Args:
            session: Session cơ sở dữ liệu.
            user_id: ID người dùng sở hữu hội thoại.
            title: Tiêu đề hội thoại đã được chuẩn hóa.
            mode: Chế độ hội thoại mặc định.

        Returns:
            RagConversationResponse: Thông tin hội thoại đã tạo.
        """
        repository = RagRepository(session=session)
        conversation_title = title or "Cuộc trò chuyện mới"
        conversation = repository.create_conversation(
            user_id=user_id,
            mode=mode,
            title=conversation_title,
        )
        session.commit()
        session.refresh(conversation)
        return self._to_conversation_response(conversation=conversation)

    def list_conversations(
        self,
        session: Session,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[RagConversationResponse], int]:
        """Lấy danh sách hội thoại của người dùng.

        Args:
            session: Session cơ sở dữ liệu.
            user_id: ID người dùng.
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.

        Returns:
            tuple[list[RagConversationResponse], int]: Danh sách hội thoại và tổng số bản ghi.
        """
        repository = RagRepository(session=session)
        items, total = repository.list_conversations(
            user_id=user_id,
            page=page,
            limit=limit,
        )
        return [
            self._to_conversation_response(conversation=item) for item in items
        ], total

    def list_messages(
        self,
        session: Session,
        conversation_id: uuid.UUID,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[RagMessageResponse], int]:
        """Lấy danh sách tin nhắn của hội thoại theo chủ sở hữu.

        Args:
            session: Session cơ sở dữ liệu.
            conversation_id: ID hội thoại.
            user_id: ID người dùng hiện tại.
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.

        Returns:
            tuple[list[RagMessageResponse], int]: Danh sách tin nhắn và tổng số bản ghi.
        """
        repository = RagRepository(session=session)
        conversation = self._get_owned_conversation(
            repository=repository,
            conversation_id=conversation_id,
            user_id=user_id,
        )
        items, total = repository.list_messages(
            conversation_id=conversation.id,
            page=page,
            limit=limit,
        )
        assistant_ids = [
            item.id for item in items if item.sender == "assistant"
        ]
        feedback_map = repository.get_feedback_map_by_message_ids(
            user_id=user_id,
            message_ids=assistant_ids,
        )
        return [
            self._to_message_response(
                message=item,
                feedback=feedback_map.get(item.id),
            )
            for item in items
        ], total

    def upsert_message_feedback(
        self,
        session: Session,
        message_id: uuid.UUID,
        user_id: str,
        payload: QaFeedbackUpsertRequest,
    ) -> QaFeedbackResponse:
        """Tạo hoặc cập nhật feedback của owner cho câu trả lời assistant.

        Args:
            session: Session cơ sở dữ liệu.
            message_id: ID tin nhắn assistant.
            user_id: ID người dùng hiện tại.
            payload: Dữ liệu rating, lý do và comment.

        Returns:
            QaFeedbackResponse: Feedback đã lưu.

        Raises:
            CustomException: Khi message không tồn tại hoặc không thuộc owner.
        """
        repository = RagRepository(session=session)
        message = repository.get_assistant_message_for_owner(
            message_id=message_id,
            user_id=user_id,
        )
        if message is None:
            raise CustomException(
                message="Không tìm thấy tin nhắn assistant",
                status_code=404,
                error_code="NOT_FOUND",
            )
        reason = payload.reason if payload.rating == "down" else None
        feedback = repository.upsert_message_feedback(
            user_id=user_id,
            conversation_id=message.conversation_id,
            message_id=message.id,
            rating=payload.rating,
            reason=reason,
            comment=payload.comment,
        )
        session.commit()
        session.refresh(feedback)
        return self._to_feedback_response(feedback=feedback)

    def delete_message_feedback(
        self,
        session: Session,
        message_id: uuid.UUID,
        user_id: str,
    ) -> None:
        """Xóa feedback của owner cho câu trả lời assistant.

        Args:
            session: Session cơ sở dữ liệu.
            message_id: ID tin nhắn assistant.
            user_id: ID người dùng hiện tại.

        Raises:
            CustomException: Khi message không tồn tại hoặc không thuộc owner.
        """
        repository = RagRepository(session=session)
        message = repository.get_assistant_message_for_owner(
            message_id=message_id,
            user_id=user_id,
        )
        if message is None:
            raise CustomException(
                message="Không tìm thấy tin nhắn assistant",
                status_code=404,
                error_code="NOT_FOUND",
            )
        repository.delete_message_feedback(
            user_id=user_id,
            message_id=message.id,
        )
        session.commit()

    def list_runs(
        self,
        session: Session,
        conversation_id: uuid.UUID,
        user_id: str,
        role: str,
        page: int,
        limit: int,
    ) -> tuple[list[QaRunSummaryResponse], int]:
        """Lấy danh sách run của hội thoại theo quyền owner hoặc admin.

        Args:
            session: Session cơ sở dữ liệu.
            conversation_id: ID hội thoại.
            user_id: ID người dùng hiện tại.
            role: Vai trò người dùng (`user` hoặc `admin`).
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.

        Returns:
            tuple[list[QaRunSummaryResponse], int]: Danh sách run và tổng số bản ghi.
        """
        repository = RagRepository(session=session)
        conversation = self._get_owned_conversation(
            repository=repository,
            conversation_id=conversation_id,
            user_id=user_id,
            role=role,
        )
        items, total = repository.list_runs(
            conversation_id=conversation.id,
            page=page,
            limit=limit,
        )
        return [self._to_run_summary_response(run=item) for item in items], total

    def get_run_detail(
        self,
        session: Session,
        run_code: str,
        user_id: str,
        role: str,
    ) -> QaRunDetailResponse:
        """Lấy chi tiết run theo run_code với quyền owner hoặc admin.

        Args:
            session: Session cơ sở dữ liệu.
            run_code: Mã run cần xem.
            user_id: ID người dùng hiện tại.
            role: Vai trò người dùng (`user` hoặc `admin`).

        Returns:
            QaRunDetailResponse: Chi tiết run kèm danh sách steps.

        Raises:
            CustomException: Khi run không tồn tại hoặc không có quyền truy cập.
        """
        repository = RagRepository(session=session)
        run = repository.get_run_by_code(run_code=run_code)
        if run is None:
            raise CustomException(
                message="Không tìm thấy run",
                status_code=404,
                error_code="NOT_FOUND",
            )
        if role != "admin":
            conversation = (
                repository.get_conversation(conversation_id=run.conversation_id)
                if run.conversation_id is not None
                else None
            )
            if conversation is None or str(conversation.user_id) != str(user_id):
                raise CustomException(
                    message="Không có quyền truy cập run",
                    status_code=403,
                    error_code="FORBIDDEN",
                )
        return self._to_run_detail_response(run=run)

    def list_admin_runs(
        self,
        session: Session,
        role: str,
        page: int,
        limit: int,
        mode: str | None = None,
        status: str | None = None,
        user: str | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> tuple[list[QaAdminRunSummaryResponse], int]:
        """Lấy danh sách run toàn hệ thống cho admin.

        Args:
            session: Session cơ sở dữ liệu.
            role: Vai trò người dùng hiện tại.
            page: Trang hiện tại.
            limit: Số bản ghi mỗi trang.
            mode: Lọc theo mode.
            status: Lọc theo trạng thái run.
            user: Lọc theo email/username/họ tên người dùng.
            from_date: Ngày bắt đầu.
            to_date: Ngày kết thúc.

        Returns:
            tuple[list[QaAdminRunSummaryResponse], int]: Danh sách run và tổng số.

        Raises:
            CustomException: Khi người dùng không phải admin.
        """
        self._require_admin(role=role)
        repository = RagRepository(session=session)
        items, total = repository.list_admin_runs(
            page=page,
            limit=limit,
            mode=mode,
            status=status,
            user=user,
            from_date=from_date,
            to_date=to_date,
        )
        return [
            self._to_admin_run_summary(
                run=run,
                user_id=owner_id,
                user_email=user_email,
                user_username=user_username,
                user_full_name=user_full_name,
            )
            for run, owner_id, user_email, user_username, user_full_name in items
        ], total

    def get_admin_stats(
        self,
        session: Session,
        role: str,
        days: int = 7,
    ) -> QaAdminStatsResponse:
        """Lấy số liệu thống kê run và feedback cho dashboard admin.

        Args:
            session: Session cơ sở dữ liệu.
            role: Vai trò người dùng hiện tại.
            days: Số ngày lấy xu hướng gần nhất.

        Returns:
            QaAdminStatsResponse: Số liệu thống kê run, feedback và xu hướng.

        Raises:
            CustomException: Khi người dùng không phải admin.
        """
        self._require_admin(role=role)
        repository = RagRepository(session=session)
        stats = repository.get_admin_run_stats()
        feedback_stats = repository.get_feedback_stats()
        daily_run_counts = repository.get_daily_run_counts(days=days)
        daily_feedback_counts = repository.get_daily_feedback_counts(days=days)

        status_counts = stats.get("status_counts", {})
        mode_counts = stats.get("mode_counts", {})
        rating_counts = feedback_stats.get("rating_counts", {})
        reason_counts = feedback_stats.get("reason_counts", {})
        feedback_by_reason = {
            reason: int(reason_counts.get(reason, 0))
            for reason in FEEDBACK_REASON_VALUES
        }
        today = datetime.now(timezone.utc).date()
        daily_runs: list[QaDailyRunCount] = []
        daily_feedback: list[QaDailyFeedbackCount] = []
        for offset in range(days - 1, -1, -1):
            day_key = (today - timedelta(days=offset)).isoformat()
            run_bucket = daily_run_counts.get(day_key, {})
            feedback_bucket = daily_feedback_counts.get(day_key, {})
            daily_runs.append(
                QaDailyRunCount(
                    date=day_key,
                    total=int(run_bucket.get("total", 0)),
                    success=int(run_bucket.get("success", 0)),
                    failed=int(run_bucket.get("failed", 0)),
                )
            )
            daily_feedback.append(
                QaDailyFeedbackCount(
                    date=day_key,
                    up=int(feedback_bucket.get("up", 0)),
                    down=int(feedback_bucket.get("down", 0)),
                )
            )
        return QaAdminStatsResponse(
            total_runs=int(stats.get("total_runs", 0)),
            success_runs=int(status_counts.get("success", 0)),
            failed_runs=int(status_counts.get("failed", 0)),
            running_runs=int(status_counts.get("running", 0)),
            content_runs=int(mode_counts.get("content", 0)),
            scenario_runs=int(mode_counts.get("scenario", 0)),
            avg_latency_ms=stats.get("avg_latency_ms"),
            runs_with_verification=int(stats.get("runs_with_verification", 0)),
            runs_with_missing_facts=int(stats.get("runs_with_missing_facts", 0)),
            feedback_total=int(rating_counts.get("up", 0))
            + int(rating_counts.get("down", 0)),
            feedback_up=int(rating_counts.get("up", 0)),
            feedback_down=int(rating_counts.get("down", 0)),
            feedback_by_reason=feedback_by_reason,
            daily_runs=daily_runs,
            daily_feedback=daily_feedback,
            trend_days=days,
        )

    @staticmethod
    def _require_admin(role: str) -> None:
        """Đảm bảo người dùng hiện tại có vai trò admin.

        Args:
            role: Vai trò người dùng hiện tại.

        Raises:
            CustomException: Khi không phải admin.
        """
        if role != "admin":
            raise CustomException(
                message="Không có quyền truy cập",
                status_code=403,
                error_code="FORBIDDEN",
            )

    def rename_conversation(
        self,
        session: Session,
        conversation_id: uuid.UUID,
        user_id: str,
        title: str,
    ) -> RagConversationResponse:
        """Đổi tên hội thoại của người dùng.

        Args:
            session: Session cơ sở dữ liệu.
            conversation_id: ID hội thoại.
            user_id: ID người dùng hiện tại.
            title: Tiêu đề mới đã được chuẩn hóa.

        Returns:
            RagConversationResponse: Hội thoại sau khi cập nhật.
        """
        repository = RagRepository(session=session)
        conversation = self._get_owned_conversation(
            repository=repository,
            conversation_id=conversation_id,
            user_id=user_id,
        )
        updated_conversation = repository.update_conversation_title(
            conversation=conversation,
            title=title,
        )
        session.commit()
        session.refresh(updated_conversation)
        return self._to_conversation_response(conversation=updated_conversation)

    def delete_conversation(
        self,
        session: Session,
        conversation_id: uuid.UUID,
        user_id: str,
    ) -> None:
        """Xóa mềm hội thoại của người dùng.

        Args:
            session: Session cơ sở dữ liệu.
            conversation_id: ID hội thoại.
            user_id: ID người dùng hiện tại.
        """
        repository = RagRepository(session=session)
        conversation = self._get_owned_conversation(
            repository=repository,
            conversation_id=conversation_id,
            user_id=user_id,
        )
        repository.soft_delete_conversation(conversation=conversation)
        session.commit()

    def _get_owned_conversation(
        self,
        repository: RagRepository,
        conversation_id: uuid.UUID,
        user_id: str,
        role: str = "user",
    ) -> RagConversation:
        """Lấy hội thoại active và kiểm tra quyền sở hữu.

        Args:
            repository: Repository truy cập dữ liệu RAG.
            conversation_id: ID hội thoại.
            user_id: ID người dùng hiện tại.
            role: Vai trò người dùng (`user` hoặc `admin`).

        Returns:
            RagConversation: Hội thoại hợp lệ thuộc người dùng hoặc admin.

        Raises:
            CustomException: Khi hội thoại không tồn tại hoặc không có quyền truy cập.
        """
        conversation = repository.get_conversation(conversation_id=conversation_id)
        if conversation is None:
            raise CustomException(
                message="Không tìm thấy hội thoại",
                status_code=404,
                error_code="NOT_FOUND",
            )
        if role != "admin" and str(conversation.user_id) != str(user_id):
            raise CustomException(
                message="Không có quyền truy cập hội thoại",
                status_code=403,
                error_code="FORBIDDEN",
            )
        return conversation

    @staticmethod
    def _to_conversation_response(
        conversation: RagConversation,
    ) -> RagConversationResponse:
        """Chuyển bản ghi hội thoại sang response schema.

        Args:
            conversation: Bản ghi hội thoại.

        Returns:
            RagConversationResponse: Dữ liệu hội thoại cho client.
        """
        return RagConversationResponse(
            id=str(conversation.id),
            user_id=str(conversation.user_id) if conversation.user_id else None,
            title=conversation.title,
            mode=conversation.mode,
            created_at=conversation.created_at.isoformat().replace("+00:00", "Z"),
            updated_at=conversation.updated_at.isoformat().replace("+00:00", "Z"),
        )

    @staticmethod
    def _format_datetime(value) -> str | None:
        """Chuyển datetime sang chuỗi ISO UTC cho response.

        Args:
            value: Giá trị datetime cần format.

        Returns:
            str | None: Chuỗi ISO hoặc None nếu giá trị rỗng.
        """
        if value is None:
            return None
        return value.isoformat().replace("+00:00", "Z")

    @staticmethod
    def _to_run_summary_response(run: RagRun) -> QaRunSummaryResponse:
        """Chuyển bản ghi run sang response tóm tắt.

        Args:
            run: Bản ghi run.

        Returns:
            QaRunSummaryResponse: Dữ liệu run tóm tắt cho client.
        """
        return QaRunSummaryResponse(
            run_code=run.run_code,
            assistant_message_id=(
                str(run.assistant_message_id)
                if run.assistant_message_id is not None
                else None
            ),
            mode=run.mode,
            status=run.status,
            latency_ms=run.latency_ms,
            created_at=ConversationService._format_datetime(run.created_at),
            completed_at=ConversationService._format_datetime(run.completed_at),
        )

    @staticmethod
    def _to_admin_run_summary(
        run: RagRun,
        user_id: uuid.UUID | None,
        user_email: str | None = None,
        user_username: str | None = None,
        user_full_name: str | None = None,
    ) -> QaAdminRunSummaryResponse:
        """Chuyển bản ghi run sang response tóm tắt cho admin.

        Args:
            run: Bản ghi run.
            user_id: ID user sở hữu conversation của run.
            user_email: Email người dùng.
            user_username: Tên đăng nhập người dùng.
            user_full_name: Họ tên người dùng.

        Returns:
            QaAdminRunSummaryResponse: Dữ liệu run cho bảng quản trị.
        """
        input_preview = (run.input_text or "").strip()
        if len(input_preview) > ADMIN_RUN_INPUT_PREVIEW_LENGTH:
            input_preview = (
                input_preview[:ADMIN_RUN_INPUT_PREVIEW_LENGTH].rstrip() + "…"
            )
        return QaAdminRunSummaryResponse(
            run_code=run.run_code,
            conversation_id=(
                str(run.conversation_id)
                if run.conversation_id is not None
                else None
            ),
            user_id=str(user_id) if user_id is not None else None,
            user_email=user_email,
            user_username=user_username,
            user_full_name=user_full_name,
            assistant_message_id=(
                str(run.assistant_message_id)
                if run.assistant_message_id is not None
                else None
            ),
            mode=run.mode,
            status=run.status,
            latency_ms=run.latency_ms,
            input_preview=input_preview,
            error_message=run.error_message,
            created_at=ConversationService._format_datetime(run.created_at),
            completed_at=ConversationService._format_datetime(run.completed_at),
        )

    @staticmethod
    def _to_run_step_response(step: RagRunStep) -> QaRunStepResponse:
        """Chuyển bản ghi step sang response.

        Args:
            step: Bản ghi run step.

        Returns:
            QaRunStepResponse: Dữ liệu step cho client.
        """
        return QaRunStepResponse(
            step_order=step.step_order,
            step_name=step.step_name,
            status=step.status,
            latency_ms=step.latency_ms,
            output_data=step.output_data,
            stats=step.stats,
            error_message=step.error_message,
        )

    @staticmethod
    def _to_run_detail_response(run: RagRun) -> QaRunDetailResponse:
        """Chuyển bản ghi run kèm steps sang response chi tiết.

        Args:
            run: Bản ghi run đã nạp steps.

        Returns:
            QaRunDetailResponse: Dữ liệu chi tiết run cho client.
        """
        steps = sorted(run.steps, key=lambda step: step.step_order)
        return QaRunDetailResponse(
            run_code=run.run_code,
            conversation_id=(
                str(run.conversation_id)
                if run.conversation_id is not None
                else None
            ),
            assistant_message_id=(
                str(run.assistant_message_id)
                if run.assistant_message_id is not None
                else None
            ),
            mode=run.mode,
            status=run.status,
            input=run.input_text,
            answer=run.answer_text,
            latency_ms=run.latency_ms,
            error_message=run.error_message,
            created_at=ConversationService._format_datetime(run.created_at),
            completed_at=ConversationService._format_datetime(run.completed_at),
            steps=[ConversationService._to_run_step_response(step) for step in steps],
        )

    @staticmethod
    def _to_feedback_response(
        feedback: RagMessageFeedback,
    ) -> QaFeedbackResponse:
        """Chuyển bản ghi feedback sang response camelCase.

        Args:
            feedback: Bản ghi feedback.

        Returns:
            QaFeedbackResponse: Dữ liệu feedback cho client.
        """
        return QaFeedbackResponse(
            id=str(feedback.id),
            message_id=str(feedback.message_id),
            conversation_id=str(feedback.conversation_id),
            rating=feedback.rating,
            reason=feedback.reason,
            comment=feedback.comment,
            created_at=ConversationService._format_datetime(feedback.created_at)
            or "",
            updated_at=ConversationService._format_datetime(feedback.updated_at)
            or "",
        )

    @staticmethod
    def _to_message_response(
        message: RagMessage,
        feedback: RagMessageFeedback | None = None,
    ) -> RagMessageResponse:
        """Chuyển bản ghi tin nhắn sang response schema.

        Args:
            message: Bản ghi tin nhắn.
            feedback: Feedback của user hiện tại cho tin nhắn nếu có.

        Returns:
            RagMessageResponse: Dữ liệu tin nhắn cho client.
        """
        return RagMessageResponse(
            id=str(message.id),
            conversation_id=str(message.conversation_id),
            sender=message.sender,
            content=message.content,
            citations=message.citations,
            metadata=message.message_metadata,
            feedback=(
                ConversationService._to_feedback_response(feedback=feedback)
                if feedback is not None
                else None
            ),
            created_at=message.created_at.isoformat().replace("+00:00", "Z"),
        )
