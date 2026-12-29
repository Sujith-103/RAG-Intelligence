"""Document, permission, chunk, and embedding ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    DEFAULT_EMBEDDING_DIM,
    Base,
    JSONType,
    TimestampMixin,
    TSVectorType,
    UUIDPrimaryKeyMixin,
    embedding_vector_type,
)

if TYPE_CHECKING:
    from app.models.knowledge_base import KnowledgeBase


class Document(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Ingested document owned by a user."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint(
            "knowledge_base_id", "content_hash", name="uq_documents_kb_content_hash"
        ),
        CheckConstraint(
            "source_type IN ('pdf', 'docx', 'txt', 'md', 'url')",
            name="source_type_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'indexed', 'failed')",
            name="status_valid",
        ),
        Index("ix_documents_owner_status", "owner_id", "status"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    knowledge_base_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stored_filename: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSONType, default=dict, nullable=False)

    knowledge_base: Mapped[KnowledgeBase | None] = relationship(back_populates="documents")
    permissions: Mapped[list[DocumentPermission]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )
    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentPermission(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Explicit sharing grant for permission-aware retrieval."""

    __tablename__ = "document_permissions"
    __table_args__ = (
        UniqueConstraint("document_id", "user_id", name="uq_doc_permissions_doc_user"),
        CheckConstraint("role IN ('owner', 'viewer')", name="role_valid"),
        Index("ix_document_permissions_user_doc", "user_id", "document_id"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), default="viewer", nullable=False)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    document: Mapped[Document] = relationship(back_populates="permissions")


class DocumentChunk(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Extracted chunk of a document with metadata and full-text search vector."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_doc_index"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_heading: Mapped[str | None] = mapped_column(String(500), nullable=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSONType, default=dict, nullable=False)
    # Generated by PostgreSQL (never pass explicitly on INSERT/UPDATE); stays SQLite-safe.
    search_tsv: Mapped[str | None] = mapped_column(
        TSVectorType,
        FetchedValue(),
        server_onupdate=FetchedValue(),
        nullable=True,
    )

    document: Mapped[Document] = relationship(back_populates="chunks")
    embedding: Mapped[ChunkEmbedding | None] = relationship(
        back_populates="chunk",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )


class ChunkEmbedding(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Vector embedding decoupled from chunk text to simplify re-indexing."""

    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        UniqueConstraint("chunk_id", name="uq_chunk_embeddings_chunk_id"),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_chunks.id", ondelete="CASCADE"),
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, default=DEFAULT_EMBEDDING_DIM, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        embedding_vector_type(DEFAULT_EMBEDDING_DIM), nullable=False
    )

    chunk: Mapped[DocumentChunk] = relationship(back_populates="embedding")
