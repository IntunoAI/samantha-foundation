"""baseline schema — memory, conversations, scheduled tasks, pgvector

Revision ID: 0001_baseline
Revises:
Create Date: 2026-04-22

Creates the full Samantha Foundation schema in one migration, squashed
from the wisdom-agents history. Fresh installs land here directly.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Enable pgvector extension (no-op if already present)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ─── agent_memories ─────────────────────────────────────────
    op.create_table(
        "agent_memories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("agent_name", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False, server_default="fact"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("network_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("emotional_charge", sa.Float(), nullable=True, server_default="0.0"),
        sa.Column("importance", sa.Float(), nullable=True, server_default="0.5"),
        sa.Column("access_count", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("embedding", Vector(1536), nullable=True),
    )
    op.create_index("ix_agent_memories_agent_name", "agent_memories", ["agent_name"])
    op.create_index("ix_agent_memories_agent_category", "agent_memories", ["agent_name", "category"])
    op.create_index("ix_agent_memories_agent_network", "agent_memories", ["agent_name", "network_id"])

    # ─── conversation_messages ──────────────────────────────────
    op.create_table(
        "conversation_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("agent_name", sa.String(), nullable=False),
        sa.Column("network_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sender_name", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("channel", sa.String(), nullable=False, server_default="message"),
        sa.Column("intuno_message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("consolidated", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_conversation_messages_agent_name", "conversation_messages", ["agent_name"])
    op.create_index("ix_conversation_agent_network", "conversation_messages", ["agent_name", "network_id"])

    # ─── scheduled_tasks ────────────────────────────────────────
    op.create_table(
        "scheduled_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("agent_name", sa.String(), nullable=False),
        sa.Column("task_type", sa.String(), nullable=False, server_default="one_shot"),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("schedule_cron", sa.String(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
    )
    op.create_index("ix_scheduled_tasks_agent_name", "scheduled_tasks", ["agent_name"])


def downgrade() -> None:
    op.drop_index("ix_scheduled_tasks_agent_name", table_name="scheduled_tasks")
    op.drop_table("scheduled_tasks")
    op.drop_index("ix_conversation_agent_network", table_name="conversation_messages")
    op.drop_index("ix_conversation_messages_agent_name", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index("ix_agent_memories_agent_network", table_name="agent_memories")
    op.drop_index("ix_agent_memories_agent_category", table_name="agent_memories")
    op.drop_index("ix_agent_memories_agent_name", table_name="agent_memories")
    op.drop_table("agent_memories")
