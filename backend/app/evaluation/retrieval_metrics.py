"""Deterministic retrieval ranking metrics with explicit document vs chunk separation."""

from __future__ import annotations

import math

from app.evaluation.types import (
    EvaluationMetric,
    RetrievalEvalInput,
    RetrievalMetricsResult,
)


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    """Deduplicate IDs while preserving first-seen rank order (prevents metric inflation)."""
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        ordered.append(key)
    return ordered


def _normalize_relevant(items: list[str]) -> set[str]:
    return {item.strip().lower() for item in items if item and item.strip()}


def precision_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float | None:
    """Fraction of top-K unique retrieved items that are relevant.

    Returns None if relevant_ids is empty (undefined ground truth).
    Returns 0.0 if k <= 0 or retrieved_ids is empty while relevant_ids is non-empty.
    """
    relevant = _normalize_relevant(relevant_ids)
    if not relevant:
        return None
    if k <= 0:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    if not top_k:
        return 0.0
    hits = sum(1 for item in top_k if item in relevant)
    return round(hits / k, 6)


def recall_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float | None:
    """Fraction of all relevant items retrieved within top-K unique results."""
    relevant = _normalize_relevant(relevant_ids)
    if not relevant:
        return None
    if k <= 0:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    if not top_k:
        return 0.0
    hits = sum(1 for item in top_k if item in relevant)
    return round(hits / len(relevant), 6)


def reciprocal_rank(
    retrieved_ids: list[str],
    relevant_ids: list[str],
    k: int | None = None,
) -> float | None:
    """Reciprocal rank (1 / rank) of the first relevant result (1-indexed)."""
    relevant = _normalize_relevant(relevant_ids)
    if not relevant:
        return None
    ranked = _dedupe_preserve_order(retrieved_ids)
    if k is not None:
        if k <= 0:
            return 0.0
        ranked = ranked[:k]
    for rank, item in enumerate(ranked, start=1):
        if item in relevant:
            return round(1.0 / rank, 6)
    return 0.0


def hit_rate_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float | None:
    """1.0 if at least one relevant item appears in top-K unique results, else 0.0."""
    relevant = _normalize_relevant(relevant_ids)
    if not relevant:
        return None
    if k <= 0:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    return 1.0 if any(item in relevant for item in top_k) else 0.0


def ndcg_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float | None:
    """Binary normalized Discounted Cumulative Gain at K.

    DCG@K = sum_{i=1..min(K, |top_k|)} rel_i / log2(i + 1)
    IDCG@K = sum_{i=1..min(K, |relevant|)} 1 / log2(i + 1)
    """
    relevant = _normalize_relevant(relevant_ids)
    if not relevant:
        return None
    if k <= 0:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    if not top_k:
        return 0.0
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, item in enumerate(top_k, start=1)
        if item in relevant
    )
    ideal_count = min(k, len(relevant))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_count + 1))
    return round(dcg / idcg, 6) if idcg > 0 else 0.0


class PrecisionAtKMetric(EvaluationMetric):
    @property
    def name(self) -> str:
        return "precision_at_k"

    @property
    def description(self) -> str:
        return "Fraction of top-K retrieved items that are relevant (deduplicated)."

    def compute(
        self,
        retrieved_ids: list[str],
        relevant_ids: list[str],
        k: int = 5,
    ) -> float | None:
        return precision_at_k(retrieved_ids, relevant_ids, k)


class RecallAtKMetric(EvaluationMetric):
    @property
    def name(self) -> str:
        return "recall_at_k"

    @property
    def description(self) -> str:
        return "Fraction of relevant items found in the top-K retrieved results."

    def compute(
        self,
        retrieved_ids: list[str],
        relevant_ids: list[str],
        k: int = 5,
    ) -> float | None:
        return recall_at_k(retrieved_ids, relevant_ids, k)


class ReciprocalRankMetric(EvaluationMetric):
    @property
    def name(self) -> str:
        return "mrr"

    @property
    def description(self) -> str:
        return "Reciprocal rank (1/rank) of the first relevant item (averaged for MRR)."

    def compute(
        self,
        retrieved_ids: list[str],
        relevant_ids: list[str],
        k: int | None = None,
    ) -> float | None:
        return reciprocal_rank(retrieved_ids, relevant_ids, k)


class HitRateAtKMetric(EvaluationMetric):
    @property
    def name(self) -> str:
        return "hit_rate_at_k"

    @property
    def description(self) -> str:
        return "Binary indicator (1.0/0.0) of whether any relevant item is in top-K."

    def compute(
        self,
        retrieved_ids: list[str],
        relevant_ids: list[str],
        k: int = 5,
    ) -> float | None:
        return hit_rate_at_k(retrieved_ids, relevant_ids, k)


class NDCGAtKMetric(EvaluationMetric):
    @property
    def name(self) -> str:
        return "ndcg_at_k"

    @property
    def description(self) -> str:
        return "Binary normalized Discounted Cumulative Gain at K."

    def compute(
        self,
        retrieved_ids: list[str],
        relevant_ids: list[str],
        k: int = 5,
    ) -> float | None:
        return ndcg_at_k(retrieved_ids, relevant_ids, k)


class RetrievalEvaluator:
    """Computes both document-level and chunk-level retrieval metrics separately."""

    def evaluate(self, data: RetrievalEvalInput) -> RetrievalMetricsResult:
        k = data.k
        return RetrievalMetricsResult(
            k=k,
            doc_precision_at_k=precision_at_k(
                data.retrieved_document_ids, data.expected_document_ids, k
            ),
            doc_recall_at_k=recall_at_k(
                data.retrieved_document_ids, data.expected_document_ids, k
            ),
            doc_mrr=reciprocal_rank(
                data.retrieved_document_ids, data.expected_document_ids, k
            ),
            doc_hit_rate_at_k=hit_rate_at_k(
                data.retrieved_document_ids, data.expected_document_ids, k
            ),
            doc_ndcg_at_k=ndcg_at_k(
                data.retrieved_document_ids, data.expected_document_ids, k
            ),
            chunk_precision_at_k=precision_at_k(
                data.retrieved_chunk_ids, data.expected_chunk_ids, k
            ),
            chunk_recall_at_k=recall_at_k(
                data.retrieved_chunk_ids, data.expected_chunk_ids, k
            ),
            chunk_mrr=reciprocal_rank(
                data.retrieved_chunk_ids, data.expected_chunk_ids, k
            ),
            chunk_hit_rate_at_k=hit_rate_at_k(
                data.retrieved_chunk_ids, data.expected_chunk_ids, k
            ),
            chunk_ndcg_at_k=ndcg_at_k(
                data.retrieved_chunk_ids, data.expected_chunk_ids, k
            ),
        )
