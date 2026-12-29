"""RAG orchestration service combining retrieval, multi-doc evidence, memory, and LLM."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.providers.llm import LLMMessage, LLMProvider
from app.providers.llm_errors import (
    LLMAuthError,
    LLMConfigurationError,
    LLMContextLengthError,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.rag.citations import extract_and_validate_citations
from app.rag.context_builder import BuiltContext, build_rag_context, sanitize_untrusted_text
from app.rag.evidence import organize_multi_document_evidence
from app.rag.prompts import (
    GROUNDED_SYSTEM_PROMPT,
    INSUFFICIENT_CONTEXT_ANSWER,
    AnswerMode,
    build_user_prompt,
)
from app.schemas.rag import (
    CitationItem,
    EvidenceIndicators,
    RAGAnswerResponse,
    RAGGenerationRequest,
    TokenUsage,
)
from app.schemas.retrieval import RetrievalMethod, RetrievalResponse, SearchRequest
from app.services.retrieval_service import UnifiedRetrievalService

_CONFLICT_HINT_RE = re.compile(
    r"\b(conflict(?:s|ing)?|contradict(?:s|ion|ory)?|disagree(?:s|ment)?|inconsistent|"
    r"however,\s+.+\s+states?)\b",
    re.IGNORECASE,
)


def compute_evidence_indicators(
    *,
    citations: list[CitationItem],
    context_chunk_count: int,
    insufficient_evidence: bool,
    answer_text: str = "",
) -> EvidenceIndicators:
    """Compute strictly non-probabilistic, evidence-based reliability metadata."""
    distinct_docs = len({c.document_id for c in citations})
    coverage = (
        round(min(1.0, len(citations) / context_chunk_count), 4)
        if context_chunk_count > 0
        else None
    )
    conflict_flag = (
        not insufficient_evidence
        and distinct_docs >= 2
        and bool(_CONFLICT_HINT_RE.search(answer_text))
    )
    return EvidenceIndicators(
        supporting_source_count=len(citations),
        distinct_document_count=distinct_docs,
        context_chunk_count=context_chunk_count,
        citation_coverage_ratio=coverage,
        insufficient_evidence=insufficient_evidence,
        potential_conflict_detected=conflict_flag,
    )


@dataclass(frozen=True)
class PreparedRAGPrompt:
    """Prepared retrieval results, bounded context, and messages ready for generation."""

    question: str
    answer_mode: AnswerMode
    retrieval: RetrievalResponse
    context: BuiltContext
    messages: list[LLMMessage]


def _map_llm_error(exc: LLMProviderError) -> AppError:
    if isinstance(exc, LLMConfigurationError):
        return AppError(
            str(exc),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="llm_not_configured",
        )
    if isinstance(exc, LLMAuthError):
        return AppError(
            str(exc),
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="llm_auth_failed",
        )
    if isinstance(exc, LLMRateLimitError):
        return AppError(
            str(exc),
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="llm_rate_limited",
        )
    if isinstance(exc, LLMTimeoutError):
        return AppError(
            str(exc),
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code="llm_timeout",
        )
    if isinstance(exc, LLMContextLengthError):
        return AppError(
            str(exc),
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="context_length_exceeded",
        )
    if isinstance(exc, LLMResponseError):
        return AppError(
            str(exc),
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="llm_invalid_response",
        )
    return AppError(
        str(exc),
        status_code=status.HTTP_502_BAD_GATEWAY,
        code="llm_provider_error",
    )


class RAGOrchestrationService:
    """Framework-independent RAG pipeline supporting answer modes, multi-doc & memory."""

    def __init__(
        self,
        *,
        retrieval_service: UnifiedRetrievalService,
        llm_provider: LLMProvider,
        settings: Settings,
    ) -> None:
        self._retrieval = retrieval_service
        self._llm = llm_provider
        self._settings = settings

    def prepare(
        self,
        *,
        kb_id: uuid.UUID,
        user_id: uuid.UUID,
        request: RAGGenerationRequest,
        history: list[LLMMessage] | None = None,
        summary: str | None = None,
    ) -> PreparedRAGPrompt:
        """Execute permission-aware retrieval and construct grounded LLM messages."""
        question = request.question.strip()
        if not question:
            raise AppError(
                "Question cannot be empty.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="invalid_query",
            )

        retrieval = self._retrieval.search_knowledge_base(
            kb_id=kb_id,
            user_id=user_id,
            payload=SearchRequest(
                query=question,
                strategy=request.strategy,
                top_k=request.top_k,
                similarity_threshold=request.similarity_threshold,
                document_ids=request.document_ids,
                rerank=request.rerank,
                mmr_diversity=request.mmr_diversity,
            ),
        )

        # Group by source document for compare/summarize reasoning modes.
        if request.answer_mode in ("compare", "summarize"):
            organized = organize_multi_document_evidence(
                retrieval.results,
                max_context_chars=self._settings.rag_max_context_chars,
                max_chunks=self._settings.rag_max_chunks_in_context,
                max_excerpt_chars=self._settings.rag_max_excerpt_chars,
            )
            context = BuiltContext(
                formatted_context=organized.formatted_context,
                sources=organized.sources,
                total_chars=organized.total_chars,
                truncated_chunks=organized.truncated_chunks,
            )
        else:
            context = build_rag_context(
                retrieval.results,
                max_context_chars=self._settings.rag_max_context_chars,
                max_chunks=self._settings.rag_max_chunks_in_context,
                max_excerpt_chars=self._settings.rag_max_excerpt_chars,
            )

        # System instructions stay strictly first and cannot be overridden by memory/history/docs.
        messages: list[LLMMessage] = [LLMMessage(role="system", content=GROUNDED_SYSTEM_PROMPT)]
        if history:
            for msg in history:
                if msg.role in ("user", "assistant") and msg.content.strip():
                    messages.append(msg)

        safe_summary = sanitize_untrusted_text(summary) if summary else None
        messages.append(
            LLMMessage(
                role="user",
                content=build_user_prompt(
                    question,
                    context.formatted_context,
                    answer_mode=request.answer_mode,
                    summary=safe_summary,
                ),
            )
        )

        return PreparedRAGPrompt(
            question=question,
            answer_mode=request.answer_mode,
            retrieval=retrieval,
            context=context,
            messages=messages,
        )

    async def answer(
        self,
        *,
        kb_id: uuid.UUID,
        user_id: uuid.UUID,
        request: RAGGenerationRequest,
        history: list[LLMMessage] | None = None,
        summary: str | None = None,
    ) -> RAGAnswerResponse:
        """Generate a complete citation-grounded answer for a knowledge-base question."""
        start = time.perf_counter()
        prepared = self.prepare(
            kb_id=kb_id,
            user_id=user_id,
            request=request,
            history=history,
            summary=summary,
        )
        strategy: RetrievalMethod = prepared.retrieval.strategy

        if not prepared.context.sources:
            total_ms = round((time.perf_counter() - start) * 1000, 2)
            return RAGAnswerResponse(
                question=prepared.question,
                answer=INSUFFICIENT_CONTEXT_ANSWER,
                answer_mode=prepared.answer_mode,
                citations=[],
                insufficient_evidence=True,
                evidence_indicators=compute_evidence_indicators(
                    citations=[],
                    context_chunk_count=0,
                    insufficient_evidence=True,
                ),
                retrieval_strategy=strategy,
                retrieval_latency_ms=prepared.retrieval.latency_ms,
                generation_latency_ms=0.0,
                total_latency_ms=total_ms,
                retrieval_metadata={
                    **prepared.retrieval.metadata,
                    "context_chunks": 0,
                    "truncated_chunks": prepared.context.truncated_chunks,
                },
            )

        gen_start = time.perf_counter()
        try:
            llm_response = await self._llm.generate(
                prepared.messages,
                temperature=self._settings.llm_temperature,
                max_tokens=self._settings.llm_max_output_tokens,
            )
        except LLMProviderError as exc:
            raise _map_llm_error(exc) from exc
        gen_ms = round((time.perf_counter() - gen_start) * 1000, 2)

        answer_text = llm_response.content.strip()
        if not answer_text:
            raise _map_llm_error(LLMResponseError("LLM provider returned an empty response."))

        citations, unverified = extract_and_validate_citations(
            answer_text, prepared.context.sources
        )
        indicators = compute_evidence_indicators(
            citations=citations,
            context_chunk_count=len(prepared.context.sources),
            insufficient_evidence=False,
            answer_text=answer_text,
        )
        usage: TokenUsage | None = None
        if llm_response.prompt_tokens is not None or llm_response.completion_tokens is not None:
            total_tokens = (
                (llm_response.prompt_tokens or 0) + (llm_response.completion_tokens or 0)
            )
            usage = TokenUsage(
                prompt_tokens=llm_response.prompt_tokens,
                completion_tokens=llm_response.completion_tokens,
                total_tokens=total_tokens,
            )

        total_ms = round((time.perf_counter() - start) * 1000, 2)
        return RAGAnswerResponse(
            question=prepared.question,
            answer=answer_text,
            answer_mode=prepared.answer_mode,
            citations=citations,
            insufficient_evidence=False,
            unverified_citation_markers=unverified,
            evidence_indicators=indicators,
            provider=llm_response.provider,
            model=llm_response.model,
            usage=usage,
            retrieval_strategy=strategy,
            retrieval_latency_ms=prepared.retrieval.latency_ms,
            generation_latency_ms=gen_ms,
            total_latency_ms=total_ms,
            retrieval_metadata={
                **prepared.retrieval.metadata,
                "context_chunks": len(prepared.context.sources),
                "context_chars": prepared.context.total_chars,
                "truncated_chunks": prepared.context.truncated_chunks,
            },
        )

    async def stream_tokens(
        self,
        prepared: PreparedRAGPrompt,
    ) -> AsyncIterator[str]:
        """Yield token chunks from the configured LLM provider."""
        try:
            async for token in self._llm.stream(
                prepared.messages,
                temperature=self._settings.llm_temperature,
                max_tokens=self._settings.llm_max_output_tokens,
            ):
                yield token
        except LLMProviderError as exc:
            raise _map_llm_error(exc) from exc
