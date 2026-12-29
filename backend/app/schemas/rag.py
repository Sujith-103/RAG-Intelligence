"""Structured citation, reliability indicator, and comparison schemas for RAG answers."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.rag.prompts import AnswerMode
from app.schemas.retrieval import RetrievalMethod


class CitationItem(BaseModel):
    """Verified citation mapped strictly to an actually retrieved chunk."""

    citation_id: int = Field(ge=1)
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    source_filename: str
    page_number: int | None = None
    section_heading: str | None = None
    excerpt: str
    score: float | None = None
    retrieval_method: RetrievalMethod | str


class EvidenceIndicators(BaseModel):
    """Non-probabilistic, evidence-based reliability metadata (never a calibrated probability)."""

    supporting_source_count: int = 0
    distinct_document_count: int = 0
    context_chunk_count: int = 0
    citation_coverage_ratio: float | None = None
    insufficient_evidence: bool = False
    potential_conflict_detected: bool = False


class TokenUsage(BaseModel):
    """Optional token accounting reported by the LLM provider."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class RAGGenerationRequest(BaseModel):
    """Validated request contract for grounded RAG answer generation."""

    question: str = Field(min_length=1, max_length=10000)
    strategy: RetrievalMethod | None = None
    answer_mode: AnswerMode = "detailed"
    top_k: int | None = Field(default=None, ge=1, le=100)
    similarity_threshold: float | None = Field(default=None, ge=-1.0, le=1.0)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    rerank: bool | None = None
    mmr_diversity: bool = False


class RAGAnswerResponse(BaseModel):
    """Structured citation-grounded answer returned by RAGOrchestrationService."""

    question: str
    answer: str
    answer_mode: AnswerMode = "detailed"
    citations: list[CitationItem] = Field(default_factory=list)
    insufficient_evidence: bool = False
    unverified_citation_markers: list[int] = Field(default_factory=list)
    evidence_indicators: EvidenceIndicators | None = None
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage | None = None
    retrieval_strategy: RetrievalMethod
    retrieval_latency_ms: float
    generation_latency_ms: float = 0.0
    total_latency_ms: float
    retrieval_metadata: dict[str, object] = Field(default_factory=dict)
