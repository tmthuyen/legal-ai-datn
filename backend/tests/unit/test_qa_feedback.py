# -*- coding: utf-8 -*-
"""Unit tests cho feedback câu trả lời QA."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import src.rag.conversation_service as conversation_service_module
from src.api.api_schemas import QaFeedbackUpsertRequest
from src.common.custom_exception import CustomException
from src.rag.conversation_service import ConversationService


class _FakeSession:
    """Session giả với các thao tác commit/refresh tối thiểu."""

    def __init__(self):
        self.committed = False
        self.refreshed = None

    def commit(self):
        """Đánh dấu đã commit."""
        self.committed = True

    def refresh(self, item):
        """Lưu lại item được refresh."""
        self.refreshed = item


def _make_feedback(message_id, conversation_id, rating="down", reason=None, comment=None):
    """Tạo bản ghi feedback giả."""
    now = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    return SimpleNamespace(
        id=uuid.uuid4(),
        message_id=message_id,
        conversation_id=conversation_id,
        rating=rating,
        reason=reason,
        comment=comment,
        created_at=now,
        updated_at=now,
    )


def test_upsert_feedback_down_owner(monkeypatch):
    """Owner tạo feedback tiêu cực kèm lý do từ message assistant hợp lệ."""
    user_id = str(uuid.uuid4())
    message_id = uuid.uuid4()
    conversation_id = uuid.uuid4()
    message = SimpleNamespace(id=message_id, conversation_id=conversation_id)
    feedback = _make_feedback(
        message_id=message_id,
        conversation_id=conversation_id,
        rating="down",
        reason="thieu_du_kien",
        comment="Thiếu dữ kiện",
    )
    created_args = {}

    def upsert(**kwargs):
        created_args.update(kwargs)
        return feedback

    fake_repository = SimpleNamespace(
        get_assistant_message_for_owner=lambda **kwargs: message,
        upsert_message_feedback=upsert,
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    session = _FakeSession()
    service = ConversationService()
    payload = QaFeedbackUpsertRequest(
        rating="down",
        reason="thieu_du_kien",
        comment="  Thiếu dữ kiện  ",
    )

    result = service.upsert_message_feedback(
        session=session,
        message_id=message_id,
        user_id=user_id,
        payload=payload,
    )

    assert session.committed is True
    assert created_args["rating"] == "down"
    assert created_args["reason"] == "thieu_du_kien"
    assert created_args["comment"] == "Thiếu dữ kiện"
    assert result.rating == "down"
    assert result.reason == "thieu_du_kien"
    assert result.created_at == "2026-12-30T10:00:00Z"


def test_upsert_feedback_up_clears_reason(monkeypatch):
    """Rating up không lưu lý do dù client gửi kèm."""
    user_id = str(uuid.uuid4())
    message_id = uuid.uuid4()
    conversation_id = uuid.uuid4()
    message = SimpleNamespace(id=message_id, conversation_id=conversation_id)
    feedback = _make_feedback(
        message_id=message_id,
        conversation_id=conversation_id,
        rating="up",
    )
    captured = {}

    def upsert(**kwargs):
        captured.update(kwargs)
        return feedback

    fake_repository = SimpleNamespace(
        get_assistant_message_for_owner=lambda **kwargs: message,
        upsert_message_feedback=upsert,
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    service = ConversationService()

    result = service.upsert_message_feedback(
        session=_FakeSession(),
        message_id=message_id,
        user_id=user_id,
        payload=QaFeedbackUpsertRequest(rating="up", reason="khac"),
    )

    assert captured["reason"] is None
    assert result.rating == "up"


def test_upsert_feedback_rejects_non_owner_or_missing_message(monkeypatch):
    """Message không thuộc owner hoặc không phải assistant bị từ chối 404."""
    fake_repository = SimpleNamespace(
        get_assistant_message_for_owner=lambda **kwargs: None,
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    service = ConversationService()

    with pytest.raises(CustomException) as exc_info:
        service.upsert_message_feedback(
            session=_FakeSession(),
            message_id=uuid.uuid4(),
            user_id=str(uuid.uuid4()),
            payload=QaFeedbackUpsertRequest(rating="up"),
        )

    assert exc_info.value.status_code == 404


def test_delete_feedback_owner(monkeypatch):
    """Owner xóa feedback hiện có của mình."""
    message_id = uuid.uuid4()
    user_id = str(uuid.uuid4())
    message = SimpleNamespace(id=message_id, conversation_id=uuid.uuid4())
    deleted = {}

    def delete_feedback(**kwargs):
        deleted.update(kwargs)
        return True

    fake_repository = SimpleNamespace(
        get_assistant_message_for_owner=lambda **kwargs: message,
        delete_message_feedback=delete_feedback,
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    session = _FakeSession()
    service = ConversationService()

    service.delete_message_feedback(
        session=session,
        message_id=message_id,
        user_id=user_id,
    )

    assert deleted["message_id"] == message_id
    assert deleted["user_id"] == user_id
    assert session.committed is True


def test_delete_feedback_rejects_non_owner(monkeypatch):
    """Không cho xóa feedback của message không thuộc owner."""
    fake_repository = SimpleNamespace(
        get_assistant_message_for_owner=lambda **kwargs: None,
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    service = ConversationService()

    with pytest.raises(CustomException) as exc_info:
        service.delete_message_feedback(
            session=_FakeSession(),
            message_id=uuid.uuid4(),
            user_id=str(uuid.uuid4()),
        )

    assert exc_info.value.status_code == 404


def test_list_messages_attaches_feedback_for_current_user(monkeypatch):
    """Danh sách message gắn feedback của đúng user và không gắn cho message user."""
    now = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    conversation_id = uuid.uuid4()
    assistant_id = uuid.uuid4()
    user_msg_id = uuid.uuid4()
    conversation = SimpleNamespace(id=conversation_id, user_id=uuid.uuid4())
    assistant_msg = SimpleNamespace(
        id=assistant_id,
        conversation_id=conversation_id,
        sender="assistant",
        content="câu trả lời",
        citations=None,
        message_metadata=None,
        created_at=now,
    )
    user_msg = SimpleNamespace(
        id=user_msg_id,
        conversation_id=conversation_id,
        sender="user",
        content="câu hỏi",
        citations=None,
        message_metadata=None,
        created_at=now,
    )
    feedback = _make_feedback(
        message_id=assistant_id,
        conversation_id=conversation_id,
        rating="up",
    )
    fake_repository = SimpleNamespace(
        get_conversation=lambda conversation_id: conversation,
        list_messages=lambda conversation_id, page, limit: ([user_msg, assistant_msg], 2),
        get_feedback_map_by_message_ids=lambda user_id, message_ids: {
            assistant_id: feedback
        },
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    service = ConversationService()

    items, total = service.list_messages(
        session=_FakeSession(),
        conversation_id=conversation_id,
        user_id=str(conversation.user_id),
        page=1,
        limit=50,
    )

    assert total == 2
    assert items[0].feedback is None
    assert items[1].feedback is not None
    assert items[1].feedback.rating == "up"
