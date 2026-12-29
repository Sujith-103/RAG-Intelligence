"""Deterministic metric aggregation across evaluation test cases."""

from __future__ import annotations

import statistics

from app.evaluation.types import CaseEvaluationResult, MetricSummary


def summarize_values(name: str, values: list[float | None]) -> MetricSummary:
    """Compute count/mean/min/max/median over non-null values without NaN leakage."""
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return MetricSummary(
            name=name,
            count=0,
            mean=None,
            min_value=None,
            max_value=None,
            median=None,
        )
    return MetricSummary(
        name=name,
        count=len(clean),
        mean=round(statistics.fmean(clean), 6),
        min_value=round(min(clean), 6),
        max_value=round(max(clean), 6),
        median=round(statistics.median(clean), 6),
    )


def aggregate_case_results(results: list[CaseEvaluationResult]) -> dict[str, MetricSummary]:
    """Aggregate document-level, chunk-level, and answer-quality metrics."""
    series: dict[str, list[float | None]] = {
        "doc_precision_at_k": [],
        "doc_recall_at_k": [],
        "doc_mrr": [],
        "doc_hit_rate_at_k": [],
        "doc_ndcg_at_k": [],
        "chunk_precision_at_k": [],
        "chunk_recall_at_k": [],
        "chunk_mrr": [],
        "chunk_hit_rate_at_k": [],
        "chunk_ndcg_at_k": [],
        "exact_match": [],
        "token_f1": [],
        "answer_relevance_lexical": [],
        "groundedness_score": [],
        "unsupported_claim_ratio": [],
        "citation_coverage": [],
        "citation_precision": [],
        "citation_recall": [],
    }
    for res in results:
        ret = res.retrieval
        series["doc_precision_at_k"].append(ret.doc_precision_at_k)
        series["doc_recall_at_k"].append(ret.doc_recall_at_k)
        series["doc_mrr"].append(ret.doc_mrr)
        series["doc_hit_rate_at_k"].append(ret.doc_hit_rate_at_k)
        series["doc_ndcg_at_k"].append(ret.doc_ndcg_at_k)
        series["chunk_precision_at_k"].append(ret.chunk_precision_at_k)
        series["chunk_recall_at_k"].append(ret.chunk_recall_at_k)
        series["chunk_mrr"].append(ret.chunk_mrr)
        series["chunk_hit_rate_at_k"].append(ret.chunk_hit_rate_at_k)
        series["chunk_ndcg_at_k"].append(ret.chunk_ndcg_at_k)
        if res.answer is not None:
            ans = res.answer
            series["exact_match"].append(ans.exact_match)
            series["token_f1"].append(ans.token_f1)
            series["answer_relevance_lexical"].append(ans.answer_relevance_lexical)
            series["groundedness_score"].append(ans.groundedness_score)
            series["unsupported_claim_ratio"].append(ans.unsupported_claim_ratio)
            series["citation_coverage"].append(ans.citation_coverage)
            series["citation_precision"].append(ans.citation_precision)
            series["citation_recall"].append(ans.citation_recall)

    return {name: summarize_values(name, vals) for name, vals in series.items()}
