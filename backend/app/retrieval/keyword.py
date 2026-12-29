"""PostgreSQL full-text keyword retrieval service."""

from __future__ import annotations

import time
import uuid

from app.core.config import Settings
from app.retrieval.errors import InvalidQueryError
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.schemas.retrieval import RetrievalResponse


class KeywordRetriever:
    """Retrieves chunks using PostgreSQL tsvector + websearch_to_tsquery + ts_rank_cd."""

    def __init__(
        self,
        *,
        retrieval_repo: RetrievalRepository,
        query_validator: QueryEmbeddingService,
        settings: Settings,
    ) -> None:
        self._repo = retrieval_repo
        self._validator = query_validator
        self._settings = settings

    def _validate_top_k(self, top_k: int | None, *, max_allowed: int | None = None) -> int:
        upper = self._settings.retrieval_max_top_k if max_allowed is None else max_allowed
        resolved = self._settings.retrieval_default_top_k if top_k is None else top_k
        if isinstance(resolved, bool) or not isinstance(resolved, int):
            raise InvalidQueryError("top_k must be an integer.")
        if resolved < 1 or resolved > upper:
            raise InvalidQueryError(f"top_k must be between 1 and {upper}.")
        return resolved

    def retrieve(
        self,
        *,
        query: str,
        user_id: uuid.UUID,
        kb_id: uuid.UUID | None = None,
        top_k: int | None = None,
        document_ids: list[uuid.UUID] | None = None,
        max_top_k_override: int | None = None,
    ) -> RetrievalResponse:
        """Run permission-aware PostgreSQL full-text keyword search."""
        cleaned_query = self._validator.validate_query(query)
        resolved_top_k = self._validate_top_k(top_k, max_allowed=max_top_k_override)

        start = time.perf_counter()
        results = self._repo.search_keyword(
            query=cleaned_query,
            user_id=user_id,
            kb_id=kb_id,
            top_k=resolved_top_k,
            document_ids=document_ids,
            timeout_ms=self._settings.retrieval_timeout_ms,
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        return RetrievalResponse(
            query=cleaned_query,
            strategy="keyword",
            results=results,
            result_count=len(results),
            latency_ms=latency_ms,
            metadata={
                "top_k": resolved_top_k,
                "parser": "websearch_to_tsquery",
                "rank_function": "ts_rank_cd",
                "knowledge_base_id": str(kb_id) if kb_id is not None else None,
            },
        )
