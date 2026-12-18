"""Service nghiệp vụ cho hội thoại RAG."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from src.api.api_schemas import RagConversationResponse, RagMessageResponse
from src.common.custom_exception import CustomException
from src.rag.model_db import RagConversation
from src.rag.repositories import RagRepository
from src.utils.logger import setup_logger

logger = setup_logger("conversation_service", "conversation_service.log")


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
        return [self._to_message_response(message=item) for item in items], total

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
    ) -> RagConversation:
        """Lấy hội thoại active và kiểm tra quyền sở hữu.

        Args:
            repository: Repository truy cập dữ liệu RAG.
            conversation_id: ID hội thoại.
            user_id: ID người dùng hiện tại.

        Returns:
            RagConversation: Hội thoại hợp lệ thuộc người dùng.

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
        if str(conversation.user_id) != str(user_id):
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
    def _to_message_response(message) -> RagMessageResponse:
        """Chuyển bản ghi tin nhắn sang response schema.

        Args:
            message: Bản ghi tin nhắn.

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
            created_at=message.created_at.isoformat().replace("+00:00", "Z"),
        )
