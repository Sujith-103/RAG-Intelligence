"""Hybrid retrieval service combining dense vector search and FTS via RRF."""

from __future__ import annotations

import math
import time
import uuid

from app.core.config import Settings
from app.retrieval.dense import DenseVectorRetriever
from app.retrieval.errors import InvalidQueryError
from app.retrieval.keyword import KeywordRetriever
from app.retrieval.query_embedding import EmbeddedQuery
from app.retrieval.rrf import reciprocal_rank_fusion
from app.schemas.retrieval import RetrievalResponse


class HybridRetriever:
    """Executes dense + keyword candidate retrieval and fuses rankings with RRF."""

    def __init__(
        self,
        *,
        dense_retriever: DenseVectorRetriever,
        keyword_retriever: KeywordRetriever,
        settings: Settings,
    ) -> None:
        self._dense = dense_retriever
        self._keyword = keyword_retriever
        self._settings = settings

    def _validate_top_k(self, top_k: int | None) -> int:
        resolved = self._settings.retrieval_default_top_k if top_k is None else top_k
        if isinstance(resolved, bool) or not isinstance(resolved, int):
            raise InvalidQueryError("top_k must be an integer.")
        if resolved < 1 or resolved > self._settings.retrieval_max_top_k:
            raise InvalidQueryError(
                f"top_k must be between 1 and {self._settings.retrieval_max_top_k}."
            )
        return resolved

    def _validate_threshold(self, similarity_threshold: float | None) -> float:
        resolved = (
            self._settings.retrieval_similarity_threshold
            if similarity_threshold is None
            else similarity_threshold
        )
        if isinstance(resolved, bool) or not isinstance(resolved, (int, float)):
            raise InvalidQueryError("similarity_threshold must be a real number.")
        as_float = float(resolved)
        if not math.isfinite(as_float) or as_float < -1.0 or as_float > 1.0:
            raise InvalidQueryError("similarity_threshold must be between -1.0 and 1.0.")
        return as_float

    def retrieve(
        self,
        *,
        query: str,
        user_id: uuid.UUID,
        kb_id: uuid.UUID | None = None,
        top_k: int | None = None,
        similarity_threshold: float | None = None,
        embedded_query: EmbeddedQuery | None = None,
        filter_embedding_model: bool = True,
        document_ids: list[uuid.UUID] | None = None,
    ) -> RetrievalResponse:
        """Run dense + keyword retrieval and fuse ranked lists using RRF."""
        resolved_top_k = self._validate_top_k(top_k)
        resolved_threshold = self._validate_threshold(similarity_threshold)
        dense_k = max(self._settings.retrieval_dense_candidate_k, resolved_top_k)
        keyword_k = max(self._settings.retrieval_keyword_candidate_k, resolved_top_k)

        start = time.perf_counter()
        dense_resp = self._dense.retrieve(
            query=query,
            user_id=user_id,
            kb_id=kb_id,
            top_k=dense_k,
            similarity_threshold=resolved_threshold,
            embedded_query=embedded_query,
            filter_embedding_model=filter_embedding_model,
            document_ids=document_ids,
            max_top_k_override=dense_k,
        )
        keyword_resp = self._keyword.retrieve(
            query=dense_resp.query,
            user_id=user_id,
            kb_id=kb_id,
            top_k=keyword_k,
            document_ids=document_ids,
            max_top_k_override=keyword_k,
        )
        fused = reciprocal_rank_fusion(
            {"dense": dense_resp.results, "keyword": keyword_resp.results},
            rrf_k=self._settings.retrieval_rrf_k,
            top_k=resolved_top_k,
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        return RetrievalResponse(
            query=dense_resp.query,
            strategy="hybrid",
            results=fused,
            result_count=len(fused),
            latency_ms=latency_ms,
            metadata={
                "top_k": resolved_top_k,
                "rrf_k": self._settings.retrieval_rrf_k,
                "similarity_threshold": resolved_threshold,
                "dense_candidates": dense_resp.result_count,
                "keyword_candidates": keyword_resp.result_count,
                "dense_latency_ms": dense_resp.latency_ms,
                "keyword_latency_ms": keyword_resp.latency_ms,
                "embedding_model": dense_resp.metadata.get("embedding_model"),
                "knowledge_base_id": str(kb_id) if kb_id is not None else None,
            },
        )
