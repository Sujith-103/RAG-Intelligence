"""Manually verified unit tests for retrieval metrics, answer metrics, and import/export."""

from __future__ import annotations

import json
import math

import pytest
from app.evaluation import (
    AnswerEvalInput,
    AnswerEvaluator,
    CaseEvaluationResult,
    FaithfulnessJudge,
    HitRateAtKMetric,
    NDCGAtKMetric,
    PrecisionAtKMetric,
    RecallAtKMetric,
    ReciprocalRankMetric,
    RetrievalEvalInput,
    RetrievalEvaluator,
    aggregate_case_results,
    answer_relevance_lexical,
    citation_correctness,
    citation_coverage,
    exact_match,
    groundedness_lexical,
    hit_rate_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    summarize_values,
    token_f1,
)
from app.evaluation.io import parse_evaluation_cases_payload, serialize_evaluation_cases


class _MockJudge(FaithfulnessJudge):
    def __init__(self, score: float | None) -> None:
        self._score = score

    def score_faithfulness(
        self, *, question: str, answer: str, context_texts: list[str]
    ) -> float | None:
        _ = (question, answer, context_texts)
        return self._score


def test_retrieval_metrics_match_hand_calculated_values() -> None:
    # Ranked retrieved: [d1, d2, d3, d4]; relevant: {d2, d4}
    retrieved = ["d1", "d2", "d3", "d4"]
    relevant = ["d2", "d4"]

    # At k=4: hits=2 -> P@4 = 2/4 = 0.5, R@4 = 2/2 = 1.0, MRR = 1/2 = 0.5, Hit = 1.0
    assert precision_at_k(retrieved, relevant, k=4) == pytest.approx(0.5)
    assert recall_at_k(retrieved, relevant, k=4) == pytest.approx(1.0)
    assert reciprocal_rank(retrieved, relevant, k=4) == pytest.approx(0.5)
    assert hit_rate_at_k(retrieved, relevant, k=4) == 1.0

    expected_dcg = (1.0 / math.log2(3)) + (1.0 / math.log2(5))
    expected_idcg = (1.0 / math.log2(2)) + (1.0 / math.log2(3))
    assert ndcg_at_k(retrieved, relevant, k=4) == pytest.approx(expected_dcg / expected_idcg, 1e-5)

    # At k=1: only d1 inspected -> zero hits everywhere
    assert precision_at_k(retrieved, relevant, k=1) == 0.0
    assert recall_at_k(retrieved, relevant, k=1) == 0.0
    assert reciprocal_rank(retrieved, relevant, k=1) == 0.0
    assert hit_rate_at_k(retrieved, relevant, k=1) == 0.0
    assert ndcg_at_k(retrieved, relevant, k=1) == 0.0

    # Metric class wrappers produce identical results
    assert PrecisionAtKMetric().compute(retrieved, relevant, k=4) == pytest.approx(0.5)
    assert RecallAtKMetric().compute(retrieved, relevant, k=4) == pytest.approx(1.0)
    assert ReciprocalRankMetric().compute(retrieved, relevant, k=4) == pytest.approx(0.5)
    assert HitRateAtKMetric().compute(retrieved, relevant, k=4) == 1.0
    assert NDCGAtKMetric().compute(retrieved, relevant, k=4) == pytest.approx(
        expected_dcg / expected_idcg, 1e-5
    )


def test_retrieval_metrics_handle_duplicates_empty_results_and_no_relevant() -> None:
    # Duplicate relevant ID cannot inflate recall or nDCG
    assert recall_at_k(["d1", "d1", "d1"], ["d1", "d2"], k=3) == pytest.approx(0.5)
    assert precision_at_k(["d1", "d1", "d1"], ["d1", "d2"], k=3) == pytest.approx(1 / 3, 1e-5)
    assert ndcg_at_k(["d1", "d1"], ["d1", "d2"], k=2) < 1.0

    # Empty retrieved with non-empty ground truth -> 0.0
    assert precision_at_k([], ["d1"], k=3) == 0.0
    assert recall_at_k([], ["d1"], k=3) == 0.0
    assert reciprocal_rank([], ["d1"]) == 0.0
    assert hit_rate_at_k([], ["d1"], k=3) == 0.0
    assert ndcg_at_k([], ["d1"], k=3) == 0.0

    # Empty ground truth -> None (undefined; never skews aggregates)
    assert precision_at_k(["d1"], [], k=3) is None
    assert recall_at_k(["d1"], [], k=3) is None
    assert reciprocal_rank(["d1"], []) is None
    assert hit_rate_at_k(["d1"], [], k=3) is None
    assert ndcg_at_k(["d1"], [], k=3) is None

    # Non-positive k
    assert precision_at_k(["d1"], ["d1"], k=0) == 0.0
    assert ndcg_at_k(["d1"], ["d1"], k=-2) == 0.0


def test_retrieval_evaluator_separates_document_and_chunk_levels() -> None:
    evaluator = RetrievalEvaluator()
    result = evaluator.evaluate(
        RetrievalEvalInput(
            retrieved_document_ids=["doc-a", "doc-b"],
            expected_document_ids=["doc-a"],
            retrieved_chunk_ids=["c-9", "c-1"],
            expected_chunk_ids=["c-1"],
            k=2,
        )
    )
    # Document-level hit at rank 1, chunk-level hit at rank 2
    assert result.doc_mrr == 1.0
    assert result.chunk_mrr == 0.5
    assert result.doc_ndcg_at_k == 1.0
    assert result.chunk_ndcg_at_k == pytest.approx(1.0 / math.log2(3), 1e-5)


def test_answer_metrics_exact_match_f1_relevance_groundedness_and_citations() -> None:
    assert exact_match("Hybrid Search combines RRF [1].", "hybrid search combines rrf") == 1.0
    assert exact_match("Dense search only.", "hybrid search") == 0.0
    assert exact_match("Anything", None) is None

    # "hybrid search" vs "hybrid vector search": overlap=2, P=2/2=1, R=2/3 -> F1=0.8
    assert token_f1("hybrid search", "hybrid vector search") == pytest.approx(0.8)
    assert token_f1("alpha", "beta") == 0.0

    # Lexical relevance heuristic
    assert (
        answer_relevance_lexical("Explain reciprocal rank fusion", "Reciprocal rank fusion") == 0.75
    )

    # Lexical groundedness + unsupported sentence indicator
    grounded, unsupported = groundedness_lexical(
        "pgvector uses HNSW cosine indexes. Mars colonists eat purple potatoes daily.",
        ["pgvector supports HNSW indexes for fast cosine similarity search."],
    )
    assert grounded is not None and 0.0 < grounded < 1.0
    assert unsupported == pytest.approx(0.5)

    # Citation coverage and correctness (chunk priority over doc)
    assert citation_coverage(2, 4) == 0.5
    assert citation_coverage(2, 0) is None
    prec, rec = citation_correctness(
        cited_document_ids=["d1", "d2"],
        cited_chunk_ids=["c1", "c3"],
        cited_source_references=[],
        expected_document_ids=["d1"],
        expected_chunk_ids=["c1", "c2"],
        expected_source_references=[],
    )
    assert prec == 0.5
    assert rec == 0.5

    # Optional LLM judge overrides heuristic explicitly
    eval_judge = AnswerEvaluator(judge=_MockJudge(0.92)).evaluate(
        AnswerEvalInput(
            question="What index does pgvector use?",
            answer_text="pgvector uses HNSW [1].",
            expected_answer="pgvector uses HNSW.",
            context_texts=["pgvector supports HNSW indexing."],
            context_chunk_count=2,
            cited_chunk_ids=["c1"],
            expected_chunk_ids=["c1"],
        )
    )
    assert eval_judge.groundedness_method == "llm_judge"
    assert eval_judge.groundedness_score == 0.92
    assert eval_judge.citation_coverage == 0.5
    assert eval_judge.citation_precision == 1.0
    assert eval_judge.citation_recall == 1.0

    # Default evaluator without judge marks method explicitly as heuristic
    eval_heur = AnswerEvaluator().evaluate(
        AnswerEvalInput(
            question="What index?",
            answer_text="HNSW index",
            context_texts=["pgvector supports HNSW index."],
        )
    )
    assert eval_heur.groundedness_method == "heuristic"
    assert any("heuristic" in note.lower() for note in eval_heur.notes)


def test_aggregation_ignores_none_and_handles_empty() -> None:
    empty_summary = summarize_values("mrr", [None, None])
    assert empty_summary.count == 0
    assert empty_summary.mean is None

    evaluator = RetrievalEvaluator()
    r1 = CaseEvaluationResult(
        item_id="1",
        retrieval=evaluator.evaluate(
            RetrievalEvalInput(["d1"], ["d1"], k=1)
        ),
    )
    r2 = CaseEvaluationResult(
        item_id="2",
        retrieval=evaluator.evaluate(
            RetrievalEvalInput(["d2"], ["d1"], k=1)
        ),
    )
    r3 = CaseEvaluationResult(
        item_id="3",
        retrieval=evaluator.evaluate(
            RetrievalEvalInput(["d1"], [], k=1)  # no expected docs -> excluded
        ),
    )
    agg = aggregate_case_results([r1, r2, r3])
    assert agg["doc_mrr"].count == 2
    assert agg["doc_mrr"].mean == pytest.approx(0.5)
    assert agg["doc_hit_rate_at_k"].mean == pytest.approx(0.5)


def test_json_and_jsonl_import_export_validation() -> None:
    sample = [
        {"question": "What is RRF?", "expected_answer": "Reciprocal Rank Fusion", "tags": ["rrf"]},
        {"question": "What dim is bge-small?", "expected_source_references": ["spec.pdf"]},
    ]
    raw_json = serialize_evaluation_cases(sample, fmt="json")
    raw_jsonl = serialize_evaluation_cases(sample, fmt="jsonl")

    parsed_json = parse_evaluation_cases_payload(raw_json, fmt="json")
    parsed_jsonl = parse_evaluation_cases_payload(raw_jsonl, fmt="jsonl")
    assert len(parsed_json) == 2
    assert len(parsed_jsonl) == 2
    assert parsed_json[0].question == "What is RRF?"

    # Reject malformed JSON, blank payload, missing required question
    with pytest.raises(ValueError):
        parse_evaluation_cases_payload("{bad json", fmt="json")
    with pytest.raises(ValueError):
        parse_evaluation_cases_payload("   ", fmt="jsonl")
    with pytest.raises(ValueError):
        parse_evaluation_cases_payload(json.dumps([{"expected_answer": "no question"}]), fmt="json")
    with pytest.raises(ValueError):
        parse_evaluation_cases_payload(
            json.dumps({"question": "ok"}) + "\nnot-json",
            fmt="jsonl",
        )
