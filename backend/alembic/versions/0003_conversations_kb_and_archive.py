"""Add knowledge_base_id and is_archived columns to conversations.

Revision ID: 0003_conv_kb_archive
Revises: 0002_kb_and_ingestion
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_conv_kb_archive"
down_revision: str | None = "0002_kb_and_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("knowledge_base_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "ix_conversations_knowledge_base_id",
        "conversations",
        ["knowledge_base_id"],
    )
    op.create_foreign_key(
        "fk_conversations_knowledge_base_id_knowledge_bases",
        "conversations",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_conversations_knowledge_base_id_knowledge_bases",
        "conversations",
        type_="foreignkey",
    )
    op.drop_index("ix_conversations_knowledge_base_id", table_name="conversations")
    op.drop_column("conversations", "is_archived")
    op.drop_column("conversations", "knowledge_base_id")
