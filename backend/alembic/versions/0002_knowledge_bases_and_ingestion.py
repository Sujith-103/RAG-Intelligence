"""Add knowledge_bases table and ingestion metadata columns on documents.

Revision ID: 0002_kb_and_ingestion
Revises: 0001_initial_schema
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_kb_and_ingestion"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_bases",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_knowledge_bases_owner_id_users",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_knowledge_bases_owner_id", "knowledge_bases", ["owner_id"])
    op.create_index(
        "ix_knowledge_bases_owner_name_lower",
        "knowledge_bases",
        ["owner_id", sa.text("lower(name)")],
        unique=True,
    )

    op.add_column(
        "documents",
        sa.Column("knowledge_base_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("original_filename", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("stored_filename", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("page_count", sa.Integer(), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "documents",
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index("ix_documents_knowledge_base_id", "documents", ["knowledge_base_id"])
    op.create_foreign_key(
        "fk_documents_knowledge_base_id_knowledge_bases",
        "documents",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_documents_stored_filename", "documents", ["stored_filename"]
    )
    op.drop_constraint("uq_documents_owner_content_hash", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_kb_content_hash",
        "documents",
        ["knowledge_base_id", "content_hash"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_documents_kb_content_hash", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_owner_content_hash",
        "documents",
        ["owner_id", "content_hash"],
    )
    op.drop_constraint("uq_documents_stored_filename", "documents", type_="unique")
    op.drop_constraint(
        "fk_documents_knowledge_base_id_knowledge_bases",
        "documents",
        type_="foreignkey",
    )
    op.drop_index("ix_documents_knowledge_base_id", table_name="documents")

    op.drop_column("documents", "processed_at")
    op.drop_column("documents", "chunk_count")
    op.drop_column("documents", "page_count")
    op.drop_column("documents", "stored_filename")
    op.drop_column("documents", "original_filename")
    op.drop_column("documents", "knowledge_base_id")

    op.drop_index("ix_knowledge_bases_owner_name_lower", table_name="knowledge_bases")
    op.drop_index("ix_knowledge_bases_owner_id", table_name="knowledge_bases")
    op.drop_table("knowledge_bases")
