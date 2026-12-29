"""Framework-independent document ingestion service and pluggable runner interface."""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.ingestion.chunker import chunk_document
from app.ingestion.errors import ExtractionError, StorageError
from app.ingestion.extractors import extract_document
from app.ingestion.models import SourceType
from app.ingestion.storage import LocalFileStorage
from app.providers.embedding import EmbeddingProvider
from app.providers.validation import EmbeddingValidationError, validate_embedding_vectors
from app.repositories.document_repo import DocumentRepository

logger = logging.getLogger(__name__)

OutcomeStatus = Literal["indexed", "skipped", "failed"]


@dataclass(frozen=True)
class IngestionOutcome:
    """Result summary returned by a single document ingestion attempt."""

    document_id: uuid.UUID
    status: OutcomeStatus
    chunk_count: int = 0
    error_message: str | None = None


class IngestionRunner(Protocol):
    """Pluggable execution contract decoupling ingestion from FastAPI BackgroundTasks."""

    def submit(self, doc_id: uuid.UUID) -> bool:
        """Schedule a document ID for ingestion; returns True when accepted."""

    def shutdown(self, *, wait: bool = True) -> None:
        """Release runner resources cleanly."""


class InlineIngestionRunner:
    """Synchronous runner executing ingestion immediately (ideal for tests/CLI)."""

    def __init__(self, service: IngestionService) -> None:
        self._service = service

    def submit(self, doc_id: uuid.UUID) -> bool:
        self._service.process_document(doc_id)
        return True

    def shutdown(self, *, wait: bool = True) -> None:
        _ = wait


class ThreadPoolIngestionRunner:
    """Lightweight stdlib ThreadPoolExecutor runner for single-node local dev.

    Note: In-process thread execution does not persist queued jobs across abrupt
    process termination. Combined with stale-processing recovery, interrupted jobs
    safely transition to 'failed' so users can retry. Swap for a durable queue
    (e.g., Postgres job table or Celery/ARQ) for multi-worker production.
    """

    def __init__(self, service: IngestionService, *, max_workers: int = 2) -> None:
        self._service = service
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, max_workers),
            thread_name_prefix="rag-ingest",
        )

    def _run_safely(self, doc_id: uuid.UUID) -> None:
        try:
            self._service.process_document(doc_id)
        except Exception as exc:
            logger.exception(
                "Unhandled ingestion worker error for document_id=%s: %s",
                doc_id,
                exc.__class__.__name__,
            )

    def submit(self, doc_id: uuid.UUID) -> bool:
        self._executor.submit(self._run_safely, doc_id)
        return True

    def shutdown(self, *, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait, cancel_futures=False)


class IngestionService:
    """Coordinates extract -> normalize -> chunk -> embed -> transactional persist.

    Opens short-lived sessions per phase so no DB transaction stays open during
    CPU/network-intensive text extraction or embedding generation.
    """

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        storage: LocalFileStorage,
        embedding_provider: EmbeddingProvider,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage
        self._embedder = embedding_provider
        self._settings = settings

    def _stale_before(self) -> datetime:
        return datetime.now(UTC) - timedelta(
            minutes=self._settings.stale_processing_timeout_minutes
        )

    def recover_stale_documents(self) -> int:
        """Mark stale 'processing' documents as failed so they can be retried safely."""
        with self._session_factory() as session:
            repo = DocumentRepository(session)
            recovered = repo.recover_stale_processing(stale_before=self._stale_before())
            if recovered:
                logger.warning("Recovered %d stale processing document(s).", recovered)
            return recovered

    def process_document(
        self,
        doc_id: uuid.UUID,
        *,
        allow_retry_failed: bool = False,
    ) -> IngestionOutcome:
        """Execute idempotent, retry-safe ingestion for a single document."""
        # Phase A: Short DB transaction to claim the document and snapshot metadata.
        with self._session_factory() as session:
            repo = DocumentRepository(session)
            claimed = repo.claim_for_processing(
                doc_id,
                stale_before=self._stale_before(),
                allow_retry_failed=allow_retry_failed,
            )
            if not claimed:
                return IngestionOutcome(document_id=doc_id, status="skipped")

            doc = repo.get_by_id(doc_id)
            if doc is None or doc.knowledge_base_id is None or not doc.stored_filename:
                if doc is not None:
                    repo.mark_failed(
                        doc_id,
                        error_message="Document storage metadata is incomplete.",
                    )
                return IngestionOutcome(
                    document_id=doc_id,
                    status="failed",
                    error_message="Document storage metadata is incomplete.",
                )

            owner_id = doc.owner_id
            kb_id = doc.knowledge_base_id
            stored_filename = doc.stored_filename
            source_type = doc.source_type
            original_filename = doc.original_filename or doc.title

        # Phase B: Extraction, normalization, chunking, and embedding with NO open DB txn.
        try:
            file_path = self._storage.resolve_path(owner_id, kb_id, stored_filename)
            if not file_path.is_file():
                raise StorageError("Stored document file could not be found.")

            extracted = extract_document(
                file_path,
                source_type=source_type,  # type: ignore[arg-type]
                original_filename=original_filename,
            )
            chunks = chunk_document(
                extracted,
                chunk_size=self._settings.chunk_size_chars,
                chunk_overlap=self._settings.chunk_overlap_chars,
            )
            if not chunks:
                raise ExtractionError(
                    "No extractable text was found in this document. "
                    "Scanned image-only PDFs are not supported without OCR."
                )

            # Generate embeddings in configured batches.
            texts = [chunk.content for chunk in chunks]
            raw_vectors: list[list[float]] = []
            batch_size = max(1, self._settings.embedding_batch_size)
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                batch_vectors = self._embedder.embed_documents(batch)
                raw_vectors.extend(batch_vectors)

            validated_vectors = validate_embedding_vectors(
                raw_vectors,
                expected_dim=self._settings.embedding_dim,
                expected_count=len(chunks),
            )
        except Exception as exc:
            safe_message = _sanitize_error_message(exc)
            logger.warning(
                "Ingestion failed for document_id=%s (%s)",
                doc_id,
                exc.__class__.__name__,
            )
            self._record_failure(doc_id, safe_message)
            return IngestionOutcome(
                document_id=doc_id,
                status="failed",
                error_message=safe_message,
            )

        # Phase C: Single atomic transaction replacing chunks/embeddings and marking indexed.
        try:
            with self._session_factory() as session:
                repo = DocumentRepository(session)
                updated = repo.replace_chunks_and_mark_indexed(
                    doc_id,
                    chunks=chunks,
                    embeddings=validated_vectors,
                    embedding_model=self._embedder.model_name,
                    embedding_dim=self._embedder.dimensions,
                    page_count=extracted.page_count,
                    raw_text=extracted.full_text,
                    doc_metadata=extracted.metadata,
                )
                if updated is None:
                    # Document was deleted while processing; nothing left to persist.
                    return IngestionOutcome(document_id=doc_id, status="skipped")
        except Exception as exc:
            safe_message = "Failed to save processed document chunks and embeddings."
            logger.exception(
                "Database persistence failed for document_id=%s: %s",
                doc_id,
                exc.__class__.__name__,
            )
            self._record_failure(doc_id, safe_message)
            return IngestionOutcome(
                document_id=doc_id,
                status="failed",
                error_message=safe_message,
            )

        return IngestionOutcome(
            document_id=doc_id,
            status="indexed",
            chunk_count=len(chunks),
        )

    def _record_failure(self, doc_id: uuid.UUID, message: str) -> None:
        try:
            with self._session_factory() as session:
                DocumentRepository(session).mark_failed(doc_id, error_message=message)
        except Exception as exc:
            logger.error(
                "Could not record failure state for document_id=%s: %s",
                doc_id,
                exc.__class__.__name__,
            )


def _sanitize_error_message(exc: Exception) -> str:
    """Return user-safe messages without exposing internal filesystem paths or traces."""
    if isinstance(exc, ExtractionError):
        return str(exc)
    if isinstance(exc, EmbeddingValidationError):
        return "Embedding validation failed for the processed document chunks."
    if isinstance(exc, StorageError):
        return "The uploaded document file is unavailable for processing."
    if isinstance(exc, RuntimeError) and "sentence-transformers" in str(exc):
        return (
            "Local embedding provider is unavailable because optional dependencies "
            "are not installed."
        )
    return "Document processing failed unexpectedly. Please retry."


def supported_source_types() -> tuple[SourceType, ...]:
    return ("pdf", "docx", "txt", "md")
