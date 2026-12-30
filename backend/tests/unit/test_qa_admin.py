# -*- coding: utf-8 -*-
"""Unit tests cho các chức năng quản trị run QA."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import src.rag.conversation_service as conversation_service_module
from src.common.custom_exception import CustomException
from src.rag.conversation_service import (
    ADMIN_RUN_INPUT_PREVIEW_LENGTH,
    ConversationService,
)


def test_require_admin_rejects_user():
    """User thường không được truy cập API admin."""
    with pytest.raises(CustomException) as exc_info:
        ConversationService._require_admin(role="user")

    assert exc_info.value.status_code == 403


def test_to_admin_run_summary_truncates_preview():
    """Input preview được rút gọn đúng độ dài cho bảng admin."""
    run = SimpleNamespace(
        run_code="20261230_100000_abcd1234",
        conversation_id=uuid.uuid4(),
        assistant_message_id=uuid.uuid4(),
        mode="scenario",
        status="success",
        latency_ms=123.0,
        input_text="x" * (ADMIN_RUN_INPUT_PREVIEW_LENGTH + 20),
        error_message=None,
        created_at=datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc),
        completed_at=datetime(2026, 12, 30, 10, 0, 2, tzinfo=timezone.utc),
    )

    summary = ConversationService._to_admin_run_summary(
        run=run,
        user_id=uuid.uuid4(),
        user_email="admin@example.com",
        user_username="admin",
        user_full_name="Quản trị viên",
    )

    assert summary.run_code == run.run_code
    assert summary.user_email == "admin@example.com"
    assert summary.user_username == "admin"
    assert summary.input_preview.endswith("…")
    assert len(summary.input_preview) == ADMIN_RUN_INPUT_PREVIEW_LENGTH + 1
    assert summary.created_at == "2026-12-30T10:00:00Z"


def test_get_admin_stats_maps_repository_data(monkeypatch):
    """Service map đúng số liệu thống kê từ repository."""
    fake_repository = SimpleNamespace(
        get_admin_run_stats=lambda: {
            "total_runs": 10,
            "status_counts": {"success": 7, "failed": 2, "running": 1},
            "mode_counts": {"content": 4, "scenario": 6},
            "avg_latency_ms": 1500.5,
            "runs_with_verification": 5,
            "runs_with_missing_facts": 3,
        },
        get_feedback_stats=lambda: {
            "rating_counts": {"up": 4, "down": 2},
            "reason_counts": {"thieu_du_kien": 2},
        },
        get_daily_run_counts=lambda days: {},
        get_daily_feedback_counts=lambda days: {},
    )
    monkeypatch.setattr(
        conversation_service_module,
        "RagRepository",
        lambda session: fake_repository,
    )
    service = ConversationService()

    stats = service.get_admin_stats(session=object(), role="admin")

    assert stats.total_runs == 10
    assert stats.success_runs == 7
    assert stats.failed_runs == 2
    assert stats.running_runs == 1
    assert stats.content_runs == 4
    assert stats.scenario_runs == 6
    assert stats.avg_latency_ms == 1500.5
    assert stats.runs_with_verification == 5
    assert stats.runs_with_missing_facts == 3
    assert stats.feedback_total == 6
    assert stats.feedback_up == 4
    assert stats.feedback_down == 2
    assert stats.feedback_by_reason["thieu_du_kien"] == 2
    assert stats.feedback_by_reason["sai_can_cu"] == 0
    assert len(stats.daily_runs) == 7
    assert len(stats.daily_feedback) == 7
    assert stats.trend_days == 7
