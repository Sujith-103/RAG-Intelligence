"""Typed retrieval request/result schemas shared across strategies and APIs."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

RetrievalMethod = Literal["dense", "keyword", "hybrid"]


class SearchRequest(BaseModel):
    """Request payload for unified knowledge-base retrieval."""

    query: str = Field(min_length=1, max_length=10000)
    strategy: RetrievalMethod | None = None
    top_k: int | None = Field(default=None, ge=1, le=100)
    similarity_threshold: float | None = Field(default=None, ge=-1.0, le=1.0)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    rerank: bool | None = None
    mmr_diversity: bool = False

    @field_validator("query")
    @classmethod
    def _strip_and_require_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Query cannot be empty or whitespace only.")
        return cleaned


class RetrievalChunkResult(BaseModel):
    """Single retrieved document chunk with provenance (never exposes disk paths)."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    chunk_index: int
    content: str
    score: float
    distance: float | None = None
    source_filename: str
    page_number: int | None = None
    section_heading: str | None = None
    token_count: int = 0
    retrieval_method: RetrievalMethod
    metadata: dict[str, object] = Field(default_factory=dict)


class RetrievalResponse(BaseModel):
    """Structured output returned by dense, keyword, or hybrid retrievers."""

    query: str
    strategy: RetrievalMethod
    results: list[RetrievalChunkResult]
    result_count: int
    latency_ms: float
    metadata: dict[str, object] = Field(default_factory=dict)
