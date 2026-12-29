"""Document repository encapsulating transactional, owner-scoped persistence."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.ingestion.models import TextChunk
from app.models.document import ChunkEmbedding, Document, DocumentChunk, DocumentPermission


class DocumentRepository:
    """Data access layer for documents, permissions, chunks, and embeddings."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, doc_id: uuid.UUID) -> Document | None:
        return self._session.get(Document, doc_id)

    def get_by_id_for_owner(
        self,
        doc_id: uuid.UUID,
        owner_id: uuid.UUID,
        *,
        populate_existing: bool = False,
    ) -> Document | None:
        stmt = select(Document).where(Document.id == doc_id, Document.owner_id == owner_id)
        if populate_existing:
            stmt = stmt.execution_options(populate_existing=True)
        return self._session.execute(stmt).scalar_one_or_none()

    def get_by_kb_and_hash(
        self,
        kb_id: uuid.UUID,
        owner_id: uuid.UUID,
        content_hash: str,
    ) -> Document | None:
        stmt = select(Document).where(
            Document.knowledge_base_id == kb_id,
            Document.owner_id == owner_id,
            Document.content_hash == content_hash,
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def list_by_kb_for_owner(
        self,
        kb_id: uuid.UUID,
        owner_id: uuid.UUID,
        *,
        status: str | None = None,
        source_type: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Document], int]:
        conditions = [
            Document.knowledge_base_id == kb_id,
            Document.owner_id == owner_id,
        ]
        if status:
            conditions.append(Document.status == status)
        if source_type:
            conditions.append(Document.source_type == source_type)
        if search and search.strip():
            pattern = f"%{search.strip().lower()}%"
            conditions.append(
                or_(
                    func.lower(Document.title).like(pattern),
                    func.lower(func.coalesce(Document.original_filename, "")).like(pattern),
                )
            )

        count_stmt = select(func.count(Document.id)).where(*conditions)
        total = int(self._session.execute(count_stmt).scalar_one())

        offset = (page - 1) * page_size
        items_stmt = (
            select(Document)
            .where(*conditions)
            .order_by(Document.created_at.desc(), Document.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self._session.execute(items_stmt).scalars().all())
        return items, total

    def list_chunks_for_owner(
        self,
        doc_id: uuid.UUID,
        owner_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[DocumentChunk], int]:
        owner_join = Document.id == DocumentChunk.document_id
        count_stmt = (
            select(func.count(DocumentChunk.id))
            .join(Document, owner_join)
            .where(DocumentChunk.document_id == doc_id, Document.owner_id == owner_id)
        )
        total = int(self._session.execute(count_stmt).scalar_one())

        offset = (page - 1) * page_size
        items_stmt = (
            select(DocumentChunk)
            .join(Document, owner_join)
            .where(DocumentChunk.document_id == doc_id, Document.owner_id == owner_id)
            .order_by(DocumentChunk.chunk_index.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self._session.execute(items_stmt).scalars().all())
        return items, total

    def create_pending_document(
        self,
        *,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        title: str,
        original_filename: str,
        stored_filename: str,
        source_type: str,
        content_hash: str,
        mime_type: str,
        file_size_bytes: int,
        metadata_json: dict[str, object] | None = None,
    ) -> Document:
        """Create a pending document and owner permission grant in one atomic transaction."""
        document = Document(
            owner_id=owner_id,
            knowledge_base_id=kb_id,
            title=title[:255],
            original_filename=original_filename[:255],
            stored_filename=stored_filename,
            source_type=source_type,
            content_hash=content_hash,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            status="pending",
            chunk_count=0,
            metadata_json=metadata_json or {},
        )
        self._session.add(document)
        try:
            self._session.flush()
            self._session.add(
                DocumentPermission(
                    document_id=document.id,
                    user_id=owner_id,
                    role="owner",
                    granted_by=owner_id,
                )
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(document)
        return document

    def claim_for_processing(
        self,
        doc_id: uuid.UUID,
        *,
        stale_before: datetime,
        allow_retry_failed: bool = False,
    ) -> bool:
        """Atomically transition a document to processing if eligible (idempotent claim)."""
        allowed_states = [
            Document.status == "pending",
            (Document.status == "processing") & (Document.updated_at <= stale_before),
        ]
        if allow_retry_failed:
            allowed_states.append(Document.status == "failed")

        stmt = (
            update(Document)
            .where(Document.id == doc_id, or_(*allowed_states))
            .values(
                status="processing",
                error_message=None,
                updated_at=datetime.now(UTC),
            )
        )
        try:
            result = self._session.execute(stmt)
            self._session.commit()
            return bool(result.rowcount and result.rowcount == 1)
        except Exception:
            self._session.rollback()
            raise

    def reset_for_retry(
        self,
        doc_id: uuid.UUID,
        owner_id: uuid.UUID,
        *,
        stale_before: datetime,
    ) -> bool:
        """Reset a failed or stale-processing document back to pending for retry."""
        eligible = or_(
            Document.status == "failed",
            (Document.status == "processing") & (Document.updated_at <= stale_before),
        )
        stmt = (
            update(Document)
            .where(Document.id == doc_id, Document.owner_id == owner_id, eligible)
            .values(
                status="pending",
                error_message=None,
                updated_at=datetime.now(UTC),
            )
        )
        try:
            result = self._session.execute(stmt)
            self._session.commit()
            return bool(result.rowcount and result.rowcount == 1)
        except Exception:
            self._session.rollback()
            raise

    def replace_chunks_and_mark_indexed(
        self,
        doc_id: uuid.UUID,
        *,
        chunks: list[TextChunk],
        embeddings: list[list[float]],
        embedding_model: str,
        embedding_dim: int,
        page_count: int | None,
        raw_text: str | None,
        doc_metadata: dict[str, object],
    ) -> Document | None:
        """Atomically replace chunks + embeddings and mark the document indexed."""
        if len(chunks) != len(embeddings):
            raise ValueError("Chunks and embeddings counts must match.")

        try:
            doc = self._session.get(Document, doc_id)
            if doc is None:
                self._session.rollback()
                return None

            # Delete prior chunks (cascades to embeddings) so retries never duplicate rows.
            self._session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))
            self._session.flush()

            now = datetime.now(UTC)
            chunk_models: list[DocumentChunk] = []
            for chunk in chunks:
                model = DocumentChunk(
                    document_id=doc_id,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    token_count=chunk.token_count,
                    page_number=chunk.page_number,
                    section_heading=chunk.section_heading,
                    metadata_json=chunk.metadata,
                )
                self._session.add(model)
                chunk_models.append(model)
            self._session.flush()

            for model, vector in zip(chunk_models, embeddings, strict=True):
                self._session.add(
                    ChunkEmbedding(
                        chunk_id=model.id,
                        model_name=embedding_model,
                        dimensions=embedding_dim,
                        embedding=vector,
                    )
                )

            merged_meta = dict(doc.metadata_json or {})
            merged_meta.update(doc_metadata)
            merged_meta["embedding_model"] = embedding_model
            merged_meta["embedding_dim"] = embedding_dim

            doc.status = "indexed"
            doc.page_count = page_count
            doc.chunk_count = len(chunks)
            doc.raw_text = raw_text
            doc.metadata_json = merged_meta
            doc.error_message = None
            doc.processed_at = now
            doc.updated_at = now

            self._session.add(doc)
            self._session.commit()
            self._session.refresh(doc)
            return doc
        except Exception:
            self._session.rollback()
            raise

    def mark_failed(self, doc_id: uuid.UUID, *, error_message: str) -> None:
        stmt = (
            update(Document)
            .where(Document.id == doc_id)
            .values(
                status="failed",
                error_message=error_message[:1000],
                updated_at=datetime.now(UTC),
            )
        )
        try:
            self._session.execute(stmt)
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

    def recover_stale_processing(self, *, stale_before: datetime) -> int:
        """Mark abandoned processing documents as failed so they can be retried safely."""
        stmt = (
            update(Document)
            .where(Document.status == "processing", Document.updated_at <= stale_before)
            .values(
                status="failed",
                error_message=(
                    "Processing timed out or was interrupted by a server restart. "
                    "Retry ingestion to continue."
                ),
                updated_at=datetime.now(UTC),
            )
        )
        try:
            result = self._session.execute(stmt)
            self._session.commit()
            return int(result.rowcount or 0)
        except Exception:
            self._session.rollback()
            raise

    def delete_for_owner(
        self, doc_id: uuid.UUID, owner_id: uuid.UUID
    ) -> tuple[uuid.UUID | None, str | None] | None:
        doc = self.get_by_id_for_owner(doc_id, owner_id)
        if doc is None:
            return None
        kb_id = doc.knowledge_base_id
        stored_filename = doc.stored_filename
        self._session.delete(doc)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        return (kb_id, stored_filename)

    def list_all_known_stored_filenames(self) -> set[str]:
        stmt = select(Document.stored_filename).where(Document.stored_filename.is_not(None))
        return {name for name in self._session.execute(stmt).scalars().all() if name}
