"""Pydantic schemas for document upload, status tracking, and chunk inspection."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

DocumentStatus = Literal["pending", "processing", "indexed", "failed"]


class DocumentResponse(BaseModel):
    """Public document representation (never exposes internal storage paths)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    owner_id: uuid.UUID
    title: str
    original_filename: str | None
    source_type: str
    mime_type: str | None
    file_size_bytes: int | None
    page_count: int | None
    chunk_count: int
    status: DocumentStatus
    error_message: str | None
    metadata_json: dict[str, object]
    processed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    """Response returned when an upload is accepted for ingestion."""

    document: DocumentResponse
    job_dispatched: bool


class DocumentListResponse(BaseModel):
    """Paginated list of documents within a knowledge base."""

    items: list[DocumentResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class DocumentStatusResponse(BaseModel):
    """Lightweight payload for polling document ingestion progress."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    status: DocumentStatus
    page_count: int | None
    chunk_count: int
    error_message: str | None
    processed_at: datetime | None
    updated_at: datetime


class DocumentChunkResponse(BaseModel):
    """Chunk preview item including source metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    content: str
    token_count: int
    page_number: int | None
    section_heading: str | None
    metadata_json: dict[str, object]


class DocumentChunkListResponse(BaseModel):
    """Paginated list of chunks belonging to a document."""

    items: list[DocumentChunkResponse]
    total: int
    page: int
    page_size: int
    has_more: bool
