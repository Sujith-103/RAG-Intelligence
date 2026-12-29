"""Pydantic schemas for conversations, messages, citations, and chat turns."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.rag.prompts import AnswerMode
from app.schemas.rag import EvidenceIndicators, TokenUsage
from app.schemas.retrieval import RetrievalMethod


def _clean_title(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Conversation title cannot be empty.")
    return cleaned[:255]


class ConversationCreate(BaseModel):
    knowledge_base_id: uuid.UUID
    title: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def _normalize_title(cls, value: str | None) -> str | None:
        return _clean_title(value) if value is not None else None


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    is_archived: bool | None = None
    knowledge_base_id: uuid.UUID | None = None

    @field_validator("title")
    @classmethod
    def _normalize_title(cls, value: str | None) -> str | None:
        return _clean_title(value) if value is not None else None


class MessageCitationResponse(BaseModel):
    """Persisted citation snapshot returned with an assistant message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    citation_index: int
    document_id: uuid.UUID | None
    chunk_id: uuid.UUID | None
    document_title: str
    page_number: int | None
    section_heading: str | None
    excerpt: str
    score: float | None


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    token_count: int
    model_used: str | None
    retrieval_strategy: str | None
    retrieval_latency_ms: float | None
    generation_latency_ms: float | None
    insufficient_evidence: bool
    citations: list[MessageCitationResponse] = Field(default_factory=list)
    created_at: datetime


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    title: str
    is_archived: bool
    mode: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(BaseModel):
    conversation: ConversationResponse
    messages: list[MessageResponse]
    total_messages: int


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class ConversationMessageRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    strategy: RetrievalMethod | None = None
    answer_mode: AnswerMode = "detailed"
    top_k: int | None = Field(default=None, ge=1, le=20)
    similarity_threshold: float | None = Field(default=None, ge=-1.0, le=1.0)
    knowledge_base_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    rerank: bool | None = None
    mmr_diversity: bool = False

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty.")
        return cleaned


class MemoryStatusResponse(BaseModel):
    """Conversation long-term summary state returned by memory endpoints."""

    conversation_id: uuid.UUID
    summary: str | None
    summary_up_to_message_id: uuid.UUID | None
    total_messages: int
    summarized: bool = False
    reason: str | None = None


class ChatTurnResponse(BaseModel):
    """Completed RAG chat turn containing persisted user and assistant messages."""

    conversation: ConversationResponse
    user_message: MessageResponse
    assistant_message: MessageResponse
    answer_mode: AnswerMode = "detailed"
    insufficient_evidence: bool
    unverified_citation_markers: list[int] = Field(default_factory=list)
    evidence_indicators: EvidenceIndicators | None = None
    provider: str | None = None
    usage: TokenUsage | None = None
