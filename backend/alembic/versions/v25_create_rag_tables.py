"""Tạo các bảng rag_* cho QA contract V2."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "v25_create_rag_tables"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Tạo schema rag_*."""
    op.create_table(
        "rag_conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False, server_default=sa.text("'Cuộc trò chuyện mới'")),
        sa.Column("mode", sa.String(length=20), nullable=False, server_default=sa.text("'content'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_rag_conversations_user_id", "rag_conversations", ["user_id"])
    op.create_index("ix_rag_conversations_deleted_at", "rag_conversations", ["deleted_at"])
    op.create_index(
        "ix_rag_conversations_user_id_updated_at_desc",
        "rag_conversations",
        ["user_id", sa.text("updated_at DESC")],
    )

    op.create_table(
        "rag_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("rag_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sender", sa.String(length=10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_rag_messages_conversation_id", "rag_messages", ["conversation_id"])
    op.create_index("ix_rag_messages_conversation_id_created_at", "rag_messages", ["conversation_id", "created_at"])

    op.create_table(
        "rag_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("run_code", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("rag_conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("rag_messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assistant_message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("rag_messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=True),
        sa.Column("config_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("run_code", name="uq_rag_runs_run_code"),
    )
    op.create_index("ix_rag_runs_conversation_id", "rag_runs", ["conversation_id"])

    op.create_table(
        "rag_run_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("rag_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_name", sa.String(length=50), nullable=False),
        sa.Column("step_order", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("output_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("stats", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("run_id", "step_order", name="uq_rag_run_steps_run_id_step_order"),
    )
    op.create_index("ix_rag_run_steps_run_id", "rag_run_steps", ["run_id"])
    op.create_index("ix_rag_run_steps_run_id_step_order", "rag_run_steps", ["run_id", "step_order"])


def downgrade() -> None:
    """Xóa schema rag_*."""
    op.drop_index("ix_rag_run_steps_run_id_step_order", table_name="rag_run_steps")
    op.drop_index("ix_rag_run_steps_run_id", table_name="rag_run_steps")
    op.drop_table("rag_run_steps")

    op.drop_index("ix_rag_runs_conversation_id", table_name="rag_runs")
    op.drop_table("rag_runs")

    op.drop_index("ix_rag_messages_conversation_id_created_at", table_name="rag_messages")
    op.drop_index("ix_rag_messages_conversation_id", table_name="rag_messages")
    op.drop_table("rag_messages")

    op.drop_index("ix_rag_conversations_user_id_updated_at_desc", table_name="rag_conversations")
    op.drop_index("ix_rag_conversations_deleted_at", table_name="rag_conversations")
    op.drop_index("ix_rag_conversations_user_id", table_name="rag_conversations")
    op.drop_table("rag_conversations")
