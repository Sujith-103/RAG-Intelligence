"""Answer-quality, citation-accuracy, and optional LLM-judge evaluators.

Note: Deterministic lexical metrics (token overlap, F1, exact match) are transparent
heuristics and MUST NOT be presented as calibrated probabilities or semantic truth.
"""

from __future__ import annotations

import re
import string
from abc import ABC, abstractmethod
from collections import Counter

from app.evaluation.types import (
    AnswerEvalInput,
    AnswerMetricsResult,
    FaithfulnessMethod,
)

_WHITESPACE_RE = re.compile(r"\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_CITATION_MARKER_RE = re.compile(r"\[\d+\]")
_PUNCT_TABLE = str.maketrans("", "", string.punctuation)
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "with",
    }
)


def normalize_answer(text: str) -> str:
    """Lowercase, strip citation markers & punctuation, and collapse whitespace."""
    cleaned = _CITATION_MARKER_RE.sub(" ", text).lower().translate(_PUNCT_TABLE)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _content_tokens(text: str) -> list[str]:
    return [tok for tok in normalize_answer(text).split() if tok and tok not in _STOPWORDS]


def exact_match(predicted: str, expected: str | None) -> float | None:
    """1.0 if normalized predicted and expected answers match exactly, else 0.0."""
    if expected is None or not expected.strip():
        return None
    return 1.0 if normalize_answer(predicted) == normalize_answer(expected) else 0.0


def token_f1(predicted: str, expected: str | None) -> float | None:
    """SQuAD-style bag-of-tokens F1 between normalized predicted and expected answers."""
    if expected is None or not expected.strip():
        return None
    pred_tokens = normalize_answer(predicted).split()
    gold_tokens = normalize_answer(expected).split()
    if not pred_tokens and not gold_tokens:
        return 1.0
    if not pred_tokens or not gold_tokens:
        return 0.0
    common = Counter(pred_tokens) & Counter(gold_tokens)
    overlap = sum(common.values())
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_tokens)
    recall = overlap / len(gold_tokens)
    return round(2 * precision * recall / (precision + recall), 6)


def answer_relevance_lexical(question: str, answer: str) -> float | None:
    """Lexical content-token coverage of question terms in the answer (heuristic)."""
    q_tokens = set(_content_tokens(question))
    if not q_tokens:
        return None
    a_tokens = set(_content_tokens(answer))
    if not a_tokens:
        return 0.0
    return round(len(q_tokens & a_tokens) / len(q_tokens), 6)


def groundedness_lexical(
    answer: str,
    context_texts: list[str],
    *,
    sentence_support_threshold: float = 0.5,
) -> tuple[float | None, float | None]:
    """Heuristic lexical groundedness + unsupported-claim sentence ratio.

    Returns (grounded_token_ratio, unsupported_claim_ratio).
    Explicitly lexical only — does not prove entailment or factual truth.
    """
    if not context_texts or not answer.strip():
        return None, None
    ctx_tokens = set(_content_tokens(" ".join(context_texts)))
    if not ctx_tokens:
        return None, None

    ans_tokens = _content_tokens(answer)
    if not ans_tokens:
        return None, None
    grounded_ratio = round(
        sum(1 for tok in ans_tokens if tok in ctx_tokens) / len(ans_tokens),
        6,
    )

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(answer) if s.strip()]
    evaluated = 0
    unsupported = 0
    for sentence in sentences:
        s_tokens = _content_tokens(sentence)
        if len(s_tokens) < 3:
            continue
        evaluated += 1
        support = sum(1 for tok in s_tokens if tok in ctx_tokens) / len(s_tokens)
        if support < sentence_support_threshold:
            unsupported += 1

    unsupported_ratio = round(unsupported / evaluated, 6) if evaluated > 0 else 0.0
    return grounded_ratio, unsupported_ratio


def citation_coverage(cited_count: int, total_context_chunks: int) -> float | None:
    """Ratio of cited unique sources to total context chunks in [0.0, 1.0]."""
    if total_context_chunks <= 0:
        return None
    return round(min(1.0, max(0, cited_count) / total_context_chunks), 6)


def citation_correctness(
    *,
    cited_document_ids: list[str],
    cited_chunk_ids: list[str],
    cited_source_references: list[str],
    expected_document_ids: list[str],
    expected_chunk_ids: list[str],
    expected_source_references: list[str],
) -> tuple[float | None, float | None]:
    """Compute (precision, recall) of cited sources against ground-truth references.

    Prefers chunk IDs when expected chunk IDs are provided, otherwise document IDs,
    otherwise normalized source reference names.
    """
    if expected_chunk_ids:
        cited = {c.strip().lower() for c in cited_chunk_ids if c.strip()}
        expected = {c.strip().lower() for c in expected_chunk_ids if c.strip()}
    elif expected_document_ids:
        cited = {d.strip().lower() for d in cited_document_ids if d.strip()}
        expected = {d.strip().lower() for d in expected_document_ids if d.strip()}
    elif expected_source_references:
        cited = {r.strip().lower() for r in cited_source_references if r.strip()}
        expected = {r.strip().lower() for r in expected_source_references if r.strip()}
    else:
        return None, None

    if not expected:
        return None, None
    if not cited:
        return 0.0, 0.0
    hits = len(cited & expected)
    return round(hits / len(cited), 6), round(hits / len(expected), 6)


class FaithfulnessJudge(ABC):
    """Optional provider-independent interface for LLM-as-a-judge groundedness."""

    @abstractmethod
    def score_faithfulness(
        self,
        *,
        question: str,
        answer: str,
        context_texts: list[str],
    ) -> float | None:
        """Return a score in [0.0, 1.0], or None if evaluation could not be completed."""


class AnswerEvaluator:
    """Combines deterministic answer metrics with an optional FaithfulnessJudge."""

    def __init__(self, judge: FaithfulnessJudge | None = None) -> None:
        self._judge = judge

    def evaluate(self, data: AnswerEvalInput) -> AnswerMetricsResult:
        notes: list[str] = []
        em = exact_match(data.answer_text, data.expected_answer)
        f1 = token_f1(data.answer_text, data.expected_answer)
        relevance = answer_relevance_lexical(data.question, data.answer_text)
        if relevance is not None:
            notes.append(
                "answer_relevance_lexical is a keyword-coverage heuristic, not semantic similarity."
            )

        grounded_score: float | None = None
        grounded_method: FaithfulnessMethod = "none"
        unsupported_ratio: float | None = None

        if self._judge is not None and data.context_texts:
            judge_score = self._judge.score_faithfulness(
                question=data.question,
                answer=data.answer_text,
                context_texts=data.context_texts,
            )
            if judge_score is not None:
                grounded_score = round(max(0.0, min(1.0, judge_score)), 6)
                grounded_method = "llm_judge"
                notes.append("groundedness_score came from an optional LLM judge.")

        if grounded_score is None and data.context_texts:
            grounded_score, unsupported_ratio = groundedness_lexical(
                data.answer_text, data.context_texts
            )
            if grounded_score is not None:
                grounded_method = "heuristic"
                notes.append(
                    "groundedness_score and unsupported_claim_ratio are lexical-overlap "
                    "heuristics, not verified entailment or calibrated probabilities."
                )

        unique_cited = len({c.strip().lower() for c in data.cited_chunk_ids if c.strip()})
        if unique_cited == 0 and data.cited_document_ids:
            unique_cited = len({d.strip().lower() for d in data.cited_document_ids if d.strip()})
        coverage = citation_coverage(unique_cited, data.context_chunk_count)
        cit_prec, cit_rec = citation_correctness(
            cited_document_ids=data.cited_document_ids,
            cited_chunk_ids=data.cited_chunk_ids,
            cited_source_references=data.cited_source_references,
            expected_document_ids=data.expected_document_ids,
            expected_chunk_ids=data.expected_chunk_ids,
            expected_source_references=data.expected_source_references,
        )

        return AnswerMetricsResult(
            exact_match=em,
            token_f1=f1,
            answer_relevance_lexical=relevance,
            groundedness_score=grounded_score,
            groundedness_method=grounded_method,
            unsupported_claim_ratio=unsupported_ratio,
            citation_coverage=coverage,
            citation_precision=cit_prec,
            citation_recall=cit_rec,
            notes=notes,
        )
