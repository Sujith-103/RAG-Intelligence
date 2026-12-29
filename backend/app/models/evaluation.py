"""Evaluation dataset, run, and result ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin


class EvaluationDataset(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Collection of benchmark questions and expected sources."""

    __tablename__ = "evaluation_datasets"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    knowledge_base_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_bases.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    items: Mapped[list[EvaluationDatasetItem]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )
    runs: Mapped[list[EvaluationRun]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class EvaluationDatasetItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Single evaluation query with ground-truth references."""

    __tablename__ = "evaluation_dataset_items"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    expected_document_ids_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    expected_chunk_ids_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    expected_source_references_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    tags_json: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    expected_answer: Mapped[str | None] = mapped_column(Text, nullable=True)

    dataset: Mapped[EvaluationDataset] = relationship(back_populates="items")


class EvaluationRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Execution of a retrieval strategy against an evaluation dataset."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint("strategy IN ('dense', 'keyword', 'hybrid')", name="strategy_valid"),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')",
            name="status_valid",
        ),
        Index("ix_evaluation_runs_dataset_created", "dataset_id", "created_at"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    knowledge_base_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_bases.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    strategy: Mapped[str] = mapped_column(String(20), nullable=False)
    top_k: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    reranker_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    llm_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    config_json: Mapped[dict[str, object]] = mapped_column(JSONType, default=dict, nullable=False)
    metrics_json: Mapped[dict[str, object]] = mapped_column(JSONType, default=dict, nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    dataset: Mapped[EvaluationDataset] = relationship(back_populates="runs")
    results: Mapped[list[EvaluationResult]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class EvaluationResult(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Per-question metric breakdown for an evaluation run."""

    __tablename__ = "evaluation_results"
    __table_args__ = (
        CheckConstraint(
            "faithfulness_method IN ('llm_judge', 'heuristic', 'none')",
            name="faithfulness_method_valid",
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evaluation_dataset_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    retrieved_chunk_ids_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    retrieved_document_ids_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    precision_at_k: Mapped[float | None] = mapped_column(Float, nullable=True)
    recall_at_k: Mapped[float | None] = mapped_column(Float, nullable=True)
    reciprocal_rank: Mapped[float | None] = mapped_column(Float, nullable=True)
    hit_at_k: Mapped[float | None] = mapped_column(Float, nullable=True)
    ndcg_at_k: Mapped[float | None] = mapped_column(Float, nullable=True)
    citation_coverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    faithfulness_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    faithfulness_method: Mapped[str] = mapped_column(String(20), default="none", nullable=False)
    chunk_metrics_json: Mapped[dict[str, object]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    answer_metrics_json: Mapped[dict[str, object]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    retrieval_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    generation_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    run: Mapped[EvaluationRun] = relationship(back_populates="results")
