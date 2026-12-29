"""Dense semantic vector retrieval service backed by pgvector."""

from __future__ import annotations

import math
import time
import uuid

from app.core.config import Settings
from app.retrieval.errors import InvalidQueryError
from app.retrieval.query_embedding import EmbeddedQuery, QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.schemas.retrieval import RetrievalResponse


class DenseVectorRetriever:
    """Retrieves semantically similar chunks using pgvector cosine distance."""

    def __init__(
        self,
        *,
        query_embedding_service: QueryEmbeddingService,
        retrieval_repo: RetrievalRepository,
        settings: Settings,
    ) -> None:
        self._query_embedder = query_embedding_service
        self._repo = retrieval_repo
        self._settings = settings

    def _validate_top_k(self, top_k: int | None, *, max_allowed: int | None = None) -> int:
        upper = self._settings.retrieval_max_top_k if max_allowed is None else max_allowed
        resolved = self._settings.retrieval_default_top_k if top_k is None else top_k
        if isinstance(resolved, bool) or not isinstance(resolved, int):
            raise InvalidQueryError("top_k must be an integer.")
        if resolved < 1 or resolved > upper:
            raise InvalidQueryError(f"top_k must be between 1 and {upper}.")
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
        max_top_k_override: int | None = None,
    ) -> RetrievalResponse:
        """Run permission-aware dense vector retrieval for a natural-language query."""
        resolved_top_k = self._validate_top_k(top_k, max_allowed=max_top_k_override)
        resolved_threshold = self._validate_threshold(similarity_threshold)

        start = time.perf_counter()
        # Allow callers (e.g., hybrid retriever in Milestone 3.2) to reuse an embedded query.
        q_emb = embedded_query or self._query_embedder.embed_query(query)
        model_filter = q_emb.model_name if filter_embedding_model else None

        results = self._repo.search_dense(
            query_vector=q_emb.vector,
            user_id=user_id,
            kb_id=kb_id,
            top_k=resolved_top_k,
            similarity_threshold=resolved_threshold,
            embedding_dim=q_emb.dimensions,
            embedding_model=model_filter,
            document_ids=document_ids,
            timeout_ms=self._settings.retrieval_timeout_ms,
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        return RetrievalResponse(
            query=q_emb.query,
            strategy="dense",
            results=results,
            result_count=len(results),
            latency_ms=latency_ms,
            metadata={
                "top_k": resolved_top_k,
                "similarity_threshold": resolved_threshold,
                "embedding_model": q_emb.model_name,
                "embedding_dim": q_emb.dimensions,
                "distance_metric": "cosine",
                "knowledge_base_id": str(kb_id) if kb_id is not None else None,
            },
        )
