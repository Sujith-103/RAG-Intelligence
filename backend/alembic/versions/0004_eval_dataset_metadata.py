"""Add KB association and rich metadata columns to evaluation datasets and items.

Revision ID: 0004_eval_dataset_metadata
Revises: 0003_conv_kb_archive
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_eval_dataset_metadata"
down_revision: str | None = "0003_conv_kb_archive"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column(
        "evaluation_datasets",
        sa.Column("knowledge_base_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index(
        "ix_evaluation_datasets_knowledge_base_id",
        "evaluation_datasets",
        ["knowledge_base_id"],
    )
    op.create_foreign_key(
        "fk_evaluation_datasets_knowledge_base_id_knowledge_bases",
        "evaluation_datasets",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "evaluation_dataset_items",
        sa.Column(
            "expected_source_references_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        "evaluation_dataset_items",
        sa.Column(
            "tags_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        "evaluation_dataset_items",
        sa.Column(
            "metadata_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("evaluation_dataset_items", "metadata_json")
    op.drop_column("evaluation_dataset_items", "tags_json")
    op.drop_column("evaluation_dataset_items", "expected_source_references_json")
    op.drop_constraint(
        "fk_evaluation_datasets_knowledge_base_id_knowledge_bases",
        "evaluation_datasets",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_evaluation_datasets_knowledge_base_id",
        table_name="evaluation_datasets",
    )
    op.drop_column("evaluation_datasets", "knowledge_base_id")
