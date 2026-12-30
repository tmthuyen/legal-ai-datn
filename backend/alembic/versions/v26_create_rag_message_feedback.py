"""Tạo bảng rag_message_feedback cho feedback câu trả lời QA."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "v26_create_rag_message_feedback"
down_revision = "v25_create_rag_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Tạo bảng và ràng buộc cho feedback theo message."""
    op.create_table(
        "rag_message_feedback",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rag_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rag_messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rating", sa.String(length=10), nullable=False),
        sa.Column("reason", sa.String(length=50), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "user_id",
            "message_id",
            name="uq_rag_message_feedback_user_id_message_id",
        ),
    )
    op.create_index(
        "ix_rag_message_feedback_user_id",
        "rag_message_feedback",
        ["user_id"],
    )
    op.create_index(
        "ix_rag_message_feedback_conversation_id",
        "rag_message_feedback",
        ["conversation_id"],
    )
    op.create_index(
        "ix_rag_message_feedback_message_id",
        "rag_message_feedback",
        ["message_id"],
    )
    op.create_index(
        "ix_rag_message_feedback_created_at",
        "rag_message_feedback",
        ["created_at"],
    )


def downgrade() -> None:
    """Xóa bảng feedback."""
    op.drop_index(
        "ix_rag_message_feedback_created_at",
        table_name="rag_message_feedback",
    )
    op.drop_index(
        "ix_rag_message_feedback_message_id",
        table_name="rag_message_feedback",
    )
    op.drop_index(
        "ix_rag_message_feedback_conversation_id",
        table_name="rag_message_feedback",
    )
    op.drop_index(
        "ix_rag_message_feedback_user_id",
        table_name="rag_message_feedback",
    )
    op.drop_table("rag_message_feedback")
