# -*- coding: utf-8 -*-
"""Unit tests cho payload lưu DB và response chi tiết run QA."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.common.custom_exception import CustomException
from src.rag.conversation_service import ConversationService
from src.rag.rag_service import (
    build_fact_extraction_step_output,
    build_verification_step_output,
)


def test_build_fact_extraction_step_output_full_fields():
    """Payload fact_extraction chứa đủ facts, grounding và predicate_names."""
    scenario_ctx = {
        "facts": {
            "facts": {"marriage.is_voluntary": True},
            "missing_facts": ["marriage.age"],
            "evidence": {"marriage.is_voluntary": "tự nguyện kết hôn"},
            "grounding_dropped": [{"predicate": "other", "reason": "no_quote"}],
        },
        "predicate_names": ["marriage.is_voluntary", "marriage.age"],
    }

    output = build_fact_extraction_step_output(scenario_ctx)

    assert output == {
        "facts": {"marriage.is_voluntary": True},
        "missing_facts": ["marriage.age"],
        "evidence": {"marriage.is_voluntary": "tự nguyện kết hôn"},
        "grounding_dropped": [{"predicate": "other", "reason": "no_quote"}],
        "predicate_names": ["marriage.is_voluntary", "marriage.age"],
        "extraction_contract_version": "v3",
    }


def test_build_fact_extraction_step_output_empty_context():
    """Context rỗng vẫn tạo payload có cấu trúc mặc định."""
    output = build_fact_extraction_step_output({})

    assert output == {
        "facts": {},
        "missing_facts": [],
        "evidence": {},
        "grounding_dropped": [],
        "predicate_names": [],
        "extraction_contract_version": "v3",
    }


def test_build_verification_step_output_keeps_full_results():
    """Payload verification giữ summary, results và verified_results."""
    results = [
        {
            "rule_id": "R1",
            "applicability_status": "APPLICABLE",
            "compliance_status": "COMPLIANT",
            "rule_status": "VERIFIED",
        }
    ]
    verified_results = [results[0]]
    summary = {
        "total_rules": 1,
        "evaluated_rules": 1,
        "pending_review_rules": 0,
        "applicability": {"APPLICABLE": 1},
        "compliance": {"COMPLIANT": 1},
    }
    scenario_ctx = {
        "verification_results": results,
        "verified_results": verified_results,
    }

    output = build_verification_step_output(
        scenario_ctx=scenario_ctx,
        summary=summary,
    )

    assert output == {
        "summary": summary,
        "results": results,
        "verified_results": verified_results,
    }


def test_to_run_detail_response_maps_and_sorts_steps():
    """Response chi tiết map đủ field và sắp xếp steps theo step_order."""
    created = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    completed = datetime(2026, 12, 30, 10, 0, 5, tzinfo=timezone.utc)
    step_two = SimpleNamespace(
        step_order=2,
        step_name="verification",
        status="completed",
        latency_ms=2.0,
        output_data={"summary": {}, "results": [], "verified_results": []},
        stats=None,
        error_message=None,
    )
    step_one = SimpleNamespace(
        step_order=1,
        step_name="retrieval",
        status="completed",
        latency_ms=1.0,
        output_data={"relevant_laws": []},
        stats={"count": 0},
        error_message=None,
    )
    run = SimpleNamespace(
        run_code="20261230_100000_abcd1234",
        conversation_id=uuid.uuid4(),
        assistant_message_id=uuid.uuid4(),
        mode="scenario",
        status="success",
        input_text="câu hỏi",
        answer_text="câu trả lời",
        latency_ms=5.0,
        error_message=None,
        created_at=created,
        completed_at=completed,
        steps=[step_two, step_one],
    )

    detail = ConversationService._to_run_detail_response(run)

    assert detail.run_code == run.run_code
    assert detail.mode == "scenario"
    assert [step.step_order for step in detail.steps] == [1, 2]
    assert detail.created_at == "2026-12-30T10:00:00Z"
    assert detail.completed_at == "2026-12-30T10:00:05Z"


class _FakeConversationRepository:
    """Repository giả cho kiểm tra quyền truy cập hội thoại."""

    def __init__(self, conversation):
        self._conversation = conversation

    def get_conversation(self, conversation_id):
        """Trả hội thoại giả đã cấu hình."""
        return self._conversation


def test_get_owned_conversation_allows_admin():
    """Admin được phép truy cập hội thoại của user khác."""
    conversation = SimpleNamespace(user_id=uuid.uuid4())
    repository = _FakeConversationRepository(conversation)
    service = ConversationService()

    result = service._get_owned_conversation(
        repository=repository,
        conversation_id=uuid.uuid4(),
        user_id=str(uuid.uuid4()),
        role="admin",
    )

    assert result is conversation


def test_get_owned_conversation_blocks_non_owner():
    """User thường không đọc được hội thoại của người khác."""
    conversation = SimpleNamespace(user_id=uuid.uuid4())
    repository = _FakeConversationRepository(conversation)
    service = ConversationService()

    with pytest.raises(CustomException) as exc_info:
        service._get_owned_conversation(
            repository=repository,
            conversation_id=uuid.uuid4(),
            user_id=str(uuid.uuid4()),
            role="user",
        )

    assert exc_info.value.status_code == 403
