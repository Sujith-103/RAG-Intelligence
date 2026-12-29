"""Core interfaces and typed result schemas for RAG evaluation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

RelevanceLevel = Literal["document", "chunk"]
FaithfulnessMethod = Literal["heuristic", "llm_judge", "none"]


class EvaluationMetric(ABC):
    """Provider-independent interface implemented by every evaluation metric."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable machine-readable metric identifier."""

    @property
    @abstractmethod
    def description(self) -> str:
        """Short description noting exact semantics and any heuristic limitations."""

    @abstractmethod
    def compute(self, *args: object, **kwargs: object) -> float | None:
        """Return a deterministic score (or None when undefined for the input)."""


@dataclass(frozen=True)
class RetrievalEvalInput:
    """Inputs needed to evaluate ranked retrieval for a single query."""

    retrieved_document_ids: list[str]
    expected_document_ids: list[str]
    retrieved_chunk_ids: list[str] = field(default_factory=list)
    expected_chunk_ids: list[str] = field(default_factory=list)
    k: int = 5


@dataclass(frozen=True)
class RetrievalMetricsResult:
    """Document-level and chunk-level retrieval metrics kept strictly separate."""

    k: int
    # Document-level relevance
    doc_precision_at_k: float | None = None
    doc_recall_at_k: float | None = None
    doc_mrr: float | None = None
    doc_hit_rate_at_k: float | None = None
    doc_ndcg_at_k: float | None = None
    # Chunk-level relevance
    chunk_precision_at_k: float | None = None
    chunk_recall_at_k: float | None = None
    chunk_mrr: float | None = None
    chunk_hit_rate_at_k: float | None = None
    chunk_ndcg_at_k: float | None = None


@dataclass(frozen=True)
class AnswerEvalInput:
    """Inputs needed to evaluate a generated answer and its citations."""

    question: str
    answer_text: str
    expected_answer: str | None = None
    context_texts: list[str] = field(default_factory=list)
    context_chunk_count: int = 0
    cited_document_ids: list[str] = field(default_factory=list)
    cited_chunk_ids: list[str] = field(default_factory=list)
    cited_source_references: list[str] = field(default_factory=list)
    expected_document_ids: list[str] = field(default_factory=list)
    expected_chunk_ids: list[str] = field(default_factory=list)
    expected_source_references: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AnswerMetricsResult:
    """Answer quality metrics explicitly flagging heuristic vs ground-truth methods."""

    exact_match: float | None = None
    token_f1: float | None = None
    answer_relevance_lexical: float | None = None
    groundedness_score: float | None = None
    groundedness_method: FaithfulnessMethod = "none"
    unsupported_claim_ratio: float | None = None
    citation_coverage: float | None = None
    citation_precision: float | None = None
    citation_recall: float | None = None
    # Always transparent about limitations (never mislabeled as calibrated probability)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CaseEvaluationResult:
    """Combined evaluation result for a single dataset test case."""

    item_id: str | None
    retrieval: RetrievalMetricsResult
    answer: AnswerMetricsResult | None = None


@dataclass(frozen=True)
class MetricSummary:
    """Aggregate statistics across non-null metric values in an evaluation run."""

    name: str
    count: int
    mean: float | None
    min_value: float | None
    max_value: float | None
    median: float | None
