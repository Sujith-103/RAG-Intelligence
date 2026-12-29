"""Provider-independent reranking abstraction and optional local implementations."""

from __future__ import annotations

import logging
import re
import threading
import time
from abc import ABC, abstractmethod
from typing import Any

from app.core.config import Settings
from app.schemas.retrieval import RetrievalChunkResult

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


class Reranker(ABC):
    """Interface for reranking bounded candidate chunk lists for a query."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical reranker identifier."""

    @abstractmethod
    def score(self, query: str, candidates: list[RetrievalChunkResult]) -> list[float]:
        """Return one numeric relevance score per candidate (higher is better)."""

    def rerank(
        self,
        *,
        query: str,
        candidates: list[RetrievalChunkResult],
        top_k: int,
        min_score: float | None = None,
    ) -> list[RetrievalChunkResult]:
        """Score, filter, deterministically sort, and annotate candidate chunks."""
        if not candidates or top_k <= 0:
            return []

        scores = self.score(query, candidates)
        if len(scores) != len(candidates):
            raise ValueError("Reranker returned a score count that does not match candidates.")

        ranked: list[tuple[float, int, str, RetrievalChunkResult]] = []
        for idx, (chunk, raw_score) in enumerate(zip(candidates, scores, strict=True)):
            numeric = float(raw_score)
            if min_score is not None and numeric < min_score:
                continue
            ranked.append((numeric, idx, str(chunk.chunk_id), chunk))

        ranked.sort(key=lambda item: (-item[0], item[1], item[2]))

        output: list[RetrievalChunkResult] = []
        for new_rank, (rerank_score, orig_idx, _cid, chunk) in enumerate(ranked[:top_k], start=1):
            meta = dict(chunk.metadata)
            meta["reranker"] = self.provider_name
            meta["rerank_score"] = round(rerank_score, 6)
            meta["original_rank"] = orig_idx + 1
            meta["reranked_rank"] = new_rank
            meta["original_score"] = chunk.score
            output.append(
                chunk.model_copy(
                    update={
                        "score": round(rerank_score, 6),
                        "metadata": meta,
                    }
                )
            )
        return output


class NoOpReranker(Reranker):
    """Pass-through fallback preserving original retrieval ordering and scores."""

    @property
    def provider_name(self) -> str:
        return "none"

    def score(self, query: str, candidates: list[RetrievalChunkResult]) -> list[float]:
        _ = query
        return [float(c.score) for c in candidates]


class LexicalOverlapReranker(Reranker):
    """Deterministic zero-dependency reranker combining query coverage and base score."""

    @property
    def provider_name(self) -> str:
        return "lexical"

    def score(self, query: str, candidates: list[RetrievalChunkResult]) -> list[float]:
        query_lower = query.strip().lower()
        query_tokens = _tokenize(query_lower)
        if not query_tokens:
            return [float(c.score) for c in candidates]

        scores: list[float] = []
        for chunk in candidates:
            haystack = f"{chunk.section_heading or ''} {chunk.content}".lower()
            chunk_tokens = _tokenize(haystack)
            overlap = len(query_tokens & chunk_tokens) / len(query_tokens)
            phrase_bonus = 0.2 if len(query_lower) >= 4 and query_lower in haystack else 0.0
            # Blend base score modestly so original semantic/RRF signal still contributes.
            base = max(0.0, min(1.0, float(chunk.score)))
            combined = 0.65 * overlap + phrase_bonus + 0.15 * base
            scores.append(min(1.0, combined))
        return scores


class CrossEncoderReranker(Reranker):
    """Lazy-loaded optional local cross-encoder reranker (requires embeddings/ML deps)."""

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        *,
        model_instance: Any = None,
    ) -> None:
        self._model_name = model_name
        self._model: Any = model_instance
        self._lock = threading.Lock()

    @property
    def provider_name(self) -> str:
        return "cross_encoder"

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import CrossEncoder
            except ImportError as exc:
                raise RuntimeError(
                    "Optional dependency 'sentence-transformers' is required for "
                    "CrossEncoderReranker. Install with: uv sync --group embeddings"
                ) from exc
            self._model = CrossEncoder(self._model_name)
            return self._model

    def score(self, query: str, candidates: list[RetrievalChunkResult]) -> list[float]:
        model = self._load_model()
        pairs = [(query, c.content) for c in candidates]
        raw = model.predict(pairs)
        if hasattr(raw, "tolist"):
            raw = raw.tolist()
        return [float(x) for x in raw]


def rerank_with_fallback(
    *,
    reranker: Reranker,
    query: str,
    candidates: list[RetrievalChunkResult],
    top_k: int,
    min_score: float | None = None,
    timeout_seconds: float = 5.0,
) -> tuple[list[RetrievalChunkResult], dict[str, object]]:
    """Apply reranker safely, falling back to original ordering on error or timeout."""
    if not candidates or reranker.provider_name == "none":
        return candidates[:top_k], {"reranked": False, "reranker": "none"}

    start = time.perf_counter()
    try:
        results = reranker.rerank(
            query=query,
            candidates=candidates,
            top_k=top_k,
            min_score=min_score,
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        if elapsed_ms > timeout_seconds * 1000:
            logger.warning(
                "Reranker '%s' exceeded soft timeout (%.1f ms > %.1f ms); using fallback.",
                reranker.provider_name,
                elapsed_ms,
                timeout_seconds * 1000,
            )
            return candidates[:top_k], {
                "reranked": False,
                "reranker": reranker.provider_name,
                "fallback_reason": "timeout",
                "rerank_latency_ms": elapsed_ms,
            }
        return results, {
            "reranked": True,
            "reranker": reranker.provider_name,
            "rerank_latency_ms": elapsed_ms,
            "rerank_candidates": len(candidates),
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.warning(
            "Reranker '%s' failed (%s); falling back to original retrieval order.",
            reranker.provider_name,
            exc.__class__.__name__,
        )
        return candidates[:top_k], {
            "reranked": False,
            "reranker": reranker.provider_name,
            "fallback_reason": "error",
            "rerank_latency_ms": elapsed_ms,
        }


def build_reranker(settings: Settings) -> Reranker:
    """Instantiate configured reranker lazily without downloading model weights."""
    if settings.reranker_provider == "lexical":
        return LexicalOverlapReranker()
    if settings.reranker_provider == "cross_encoder":
        return CrossEncoderReranker(model_name=settings.reranker_model)
    return NoOpReranker()
