"""Unified retrieval orchestration service with optional reranking and MMR diversity."""

from __future__ import annotations

import uuid

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.retrieval.dense import DenseVectorRetriever
from app.retrieval.diversity import apply_mmr_diversity
from app.retrieval.errors import (
    InvalidQueryError,
    QueryEmbeddingError,
    RetrievalError,
    RetrievalTimeoutError,
)
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.keyword import KeywordRetriever
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.retrieval.reranker import (
    LexicalOverlapReranker,
    Reranker,
    build_reranker,
    rerank_with_fallback,
)
from app.schemas.retrieval import RetrievalMethod, RetrievalResponse, SearchRequest

SUPPORTED_STRATEGIES: frozenset[RetrievalMethod] = frozenset({"dense", "keyword", "hybrid"})


class UnifiedRetrievalService:
    """Single entry point coordinating authorization, retrieval, reranking, and diversity."""

    def __init__(
        self,
        *,
        retrieval_repo: RetrievalRepository,
        query_embedding_service: QueryEmbeddingService,
        settings: Settings,
        reranker: Reranker | None = None,
    ) -> None:
        self._repo = retrieval_repo
        self._settings = settings
        self._reranker = reranker or build_reranker(settings)
        self._dense = DenseVectorRetriever(
            query_embedding_service=query_embedding_service,
            retrieval_repo=retrieval_repo,
            settings=settings,
        )
        self._keyword = KeywordRetriever(
            retrieval_repo=retrieval_repo,
            query_validator=query_embedding_service,
            settings=settings,
        )
        self._hybrid = HybridRetriever(
            dense_retriever=self._dense,
            keyword_retriever=self._keyword,
            settings=settings,
        )

    def search_knowledge_base(
        self,
        *,
        kb_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: SearchRequest,
    ) -> RetrievalResponse:
        """Authorize KB access and execute retrieval (+ optional reranking & MMR)."""
        if not self._repo.user_can_access_knowledge_base(kb_id, user_id):
            raise AppError(
                "Knowledge base not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="knowledge_base_not_found",
            )

        strategy: RetrievalMethod = payload.strategy or self._settings.retrieval_default_strategy
        if strategy not in SUPPORTED_STRATEGIES:
            raise AppError(
                f"Unsupported retrieval strategy: '{strategy}'.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="invalid_strategy",
            )

        final_top_k = payload.top_k or self._settings.retrieval_default_top_k
        if final_top_k < 1 or final_top_k > self._settings.retrieval_max_top_k:
            raise AppError(
                f"top_k must be between 1 and {self._settings.retrieval_max_top_k}.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="invalid_query",
            )

        use_rerank = self._settings.reranker_enabled if payload.rerank is None else payload.rerank
        fetch_k = (
            max(self._settings.reranker_candidate_k, final_top_k)
            if (use_rerank or payload.mmr_diversity)
            else final_top_k
        )
        doc_ids = payload.document_ids or None

        try:
            if strategy == "dense":
                response = self._dense.retrieve(
                    query=payload.query,
                    user_id=user_id,
                    kb_id=kb_id,
                    top_k=fetch_k,
                    similarity_threshold=payload.similarity_threshold,
                    document_ids=doc_ids,
                    max_top_k_override=fetch_k,
                )
            elif strategy == "keyword":
                response = self._keyword.retrieve(
                    query=payload.query,
                    user_id=user_id,
                    kb_id=kb_id,
                    top_k=fetch_k,
                    document_ids=doc_ids,
                    max_top_k_override=fetch_k,
                )
            else:
                response = self._hybrid.retrieve(
                    query=payload.query,
                    user_id=user_id,
                    kb_id=kb_id,
                    top_k=fetch_k,
                    similarity_threshold=payload.similarity_threshold,
                    document_ids=doc_ids,
                )
        except InvalidQueryError as exc:
            raise AppError(
                str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="invalid_query",
            ) from exc
        except QueryEmbeddingError as exc:
            raise AppError(
                str(exc),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="embedding_provider_unavailable",
            ) from exc
        except RetrievalTimeoutError as exc:
            raise AppError(
                str(exc),
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                code="retrieval_timeout",
            ) from exc
        except RetrievalError as exc:
            raise AppError(
                "Retrieval failed due to a database error.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="retrieval_failed",
            ) from exc

        results = response.results
        metadata = dict(response.metadata)
        metadata["top_k"] = final_top_k
        if doc_ids:
            metadata["document_filter_count"] = len(doc_ids)

        # Optional bounded reranking (fallback safely to retrieval order on error/timeout).
        if use_rerank and results:
            active_reranker: Reranker = (
                LexicalOverlapReranker()
                if self._reranker.provider_name == "none"
                else self._reranker
            )
            rerank_pool = final_top_k if not payload.mmr_diversity else len(results)
            results, rerank_meta = rerank_with_fallback(
                reranker=active_reranker,
                query=response.query,
                candidates=results,
                top_k=rerank_pool,
                min_score=self._settings.reranker_min_score,
                timeout_seconds=self._settings.reranker_timeout_seconds,
            )
            metadata.update(rerank_meta)
        else:
            metadata["reranked"] = False

        # Optional MMR diversity selection.
        if payload.mmr_diversity and results:
            results = apply_mmr_diversity(
                results,
                top_k=final_top_k,
                lambda_param=self._settings.mmr_lambda,
            )
            metadata["mmr_applied"] = True
            metadata["mmr_lambda"] = self._settings.mmr_lambda
        else:
            results = results[:final_top_k]
            metadata["mmr_applied"] = False

        return response.model_copy(
            update={
                "results": results,
                "result_count": len(results),
                "metadata": metadata,
            }
        )
