"""Add execution lifecycle, config, and detailed metric columns for evaluation runs.

Revision ID: 0005_eval_run_execution
Revises: 0004_eval_dataset_metadata
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_eval_run_execution"
down_revision: str | None = "0004_eval_dataset_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column(
        "evaluation_runs",
        sa.Column("knowledge_base_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "evaluation_runs",
        sa.Column(
            "config_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column(
        "evaluation_runs",
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "evaluation_runs",
        sa.Column("completed_cases", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "evaluation_runs",
        sa.Column("failed_cases", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("evaluation_runs", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column(
        "evaluation_runs",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "evaluation_runs",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_evaluation_runs_knowledge_base_id",
        "evaluation_runs",
        ["knowledge_base_id"],
    )
    op.create_foreign_key(
        "fk_evaluation_runs_knowledge_base_id_knowledge_bases",
        "evaluation_runs",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("ck_evaluation_runs_status_valid", "evaluation_runs", type_="check")
    op.create_check_constraint(
        "ck_evaluation_runs_status_valid",
        "evaluation_runs",
        "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')",
    )

    op.add_column(
        "evaluation_results",
        sa.Column(
            "retrieved_document_ids_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column("evaluation_results", sa.Column("ndcg_at_k", sa.Float(), nullable=True))
    op.add_column(
        "evaluation_results",
        sa.Column(
            "chunk_metrics_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column(
        "evaluation_results",
        sa.Column(
            "answer_metrics_json",
            _JSON_TYPE,
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column("evaluation_results", sa.Column("error_message", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("evaluation_results", "error_message")
    op.drop_column("evaluation_results", "answer_metrics_json")
    op.drop_column("evaluation_results", "chunk_metrics_json")
    op.drop_column("evaluation_results", "ndcg_at_k")
    op.drop_column("evaluation_results", "retrieved_document_ids_json")

    op.drop_constraint("ck_evaluation_runs_status_valid", "evaluation_runs", type_="check")
    op.create_check_constraint(
        "ck_evaluation_runs_status_valid",
        "evaluation_runs",
        "status IN ('pending', 'running', 'completed', 'failed')",
    )
    op.drop_constraint(
        "fk_evaluation_runs_knowledge_base_id_knowledge_bases",
        "evaluation_runs",
        type_="foreignkey",
    )
    op.drop_index("ix_evaluation_runs_knowledge_base_id", table_name="evaluation_runs")
    op.drop_column("evaluation_runs", "completed_at")
    op.drop_column("evaluation_runs", "started_at")
    op.drop_column("evaluation_runs", "error_message")
    op.drop_column("evaluation_runs", "failed_cases")
    op.drop_column("evaluation_runs", "completed_cases")
    op.drop_column("evaluation_runs", "total_cases")
    op.drop_column("evaluation_runs", "config_json")
    op.drop_column("evaluation_runs", "knowledge_base_id")
