"""Application service for document uploads, listing, status polling, retry, and deletion."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from fastapi import status
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.errors import AppError
from app.ingestion.errors import (
    FileTooLargeError,
    FileValidationError,
    StorageError,
    UnsupportedFileTypeError,
)
from app.ingestion.storage import LocalFileStorage
from app.ingestion.validator import stream_to_temp_file, validate_upload_file
from app.models.document import Document
from app.repositories.document_repo import DocumentRepository
from app.repositories.knowledge_base_repo import KnowledgeBaseRepository
from app.schemas.document import (
    DocumentChunkListResponse,
    DocumentChunkResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentStatusResponse,
    DocumentUploadResponse,
)
from app.services.ingestion_service import IngestionRunner

logger = logging.getLogger(__name__)


def _derive_title(sanitized_filename: str) -> str:
    stem = Path(sanitized_filename).stem.strip()
    return (stem or sanitized_filename or "Untitled document")[:255]


class DocumentService:
    """Business logic coordinating upload validation, storage, and ingestion dispatch."""

    def __init__(
        self,
        *,
        doc_repo: DocumentRepository,
        kb_repo: KnowledgeBaseRepository,
        storage: LocalFileStorage,
        runner: IngestionRunner,
        settings: Settings,
    ) -> None:
        self._docs = doc_repo
        self._kbs = kb_repo
        self._storage = storage
        self._runner = runner
        self._settings = settings

    def upload_document(
        self,
        *,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        filename: str | None,
        file_stream: BinaryIO,
    ) -> DocumentUploadResponse:
        self._require_owned_kb(kb_id, owner_id)

        temp_path: Path | None = None
        try:
            temp_path, _size_bytes, content_hash = stream_to_temp_file(
                file_stream,
                temp_dir=self._storage.temp_dir,
                max_size_bytes=self._settings.max_upload_size_bytes,
            )
            validated = validate_upload_file(
                temp_path,
                filename,
                max_size_bytes=self._settings.max_upload_size_bytes,
                max_docx_entries=self._settings.max_docx_entries,
                max_docx_uncompressed_bytes=self._settings.max_docx_uncompressed_bytes,
                max_docx_compression_ratio=self._settings.max_docx_compression_ratio,
                content_hash=content_hash,
            )
        except FileTooLargeError as exc:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise AppError(
                str(exc),
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                code="file_too_large",
            ) from exc
        except UnsupportedFileTypeError as exc:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise AppError(
                str(exc),
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                code="unsupported_file_type",
            ) from exc
        except FileValidationError as exc:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise AppError(
                str(exc),
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_file",
            ) from exc
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise

        # Reject duplicates inside the same knowledge base before moving file into storage.
        existing = self._docs.get_by_kb_and_hash(kb_id, owner_id, validated.content_hash)
        if existing is not None:
            temp_path.unlink(missing_ok=True)
            raise AppError(
                "This document already exists in the selected knowledge base.",
                status_code=status.HTTP_409_CONFLICT,
                code="document_already_exists",
                details={"existing_document_id": str(existing.id)},
            )

        try:
            stored = self._storage.save_from_temp(
                temp_path,
                owner_id=owner_id,
                kb_id=kb_id,
                source_type=validated.source_type,
                content_hash=validated.content_hash,
                size_bytes=validated.size_bytes,
            )
        except StorageError as exc:
            temp_path.unlink(missing_ok=True)
            raise AppError(
                "Unable to store the uploaded file.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="storage_error",
            ) from exc

        try:
            doc = self._docs.create_pending_document(
                owner_id=owner_id,
                kb_id=kb_id,
                title=_derive_title(validated.sanitized_filename),
                original_filename=validated.sanitized_filename,
                stored_filename=stored.stored_filename,
                source_type=validated.source_type,
                content_hash=validated.content_hash,
                mime_type=validated.mime_type,
                file_size_bytes=validated.size_bytes,
            )
        except IntegrityError as exc:
            # Handle race condition where duplicate row committed concurrently.
            self._safe_unlink(owner_id, kb_id, stored.stored_filename)
            raise AppError(
                "This document already exists in the selected knowledge base.",
                status_code=status.HTTP_409_CONFLICT,
                code="document_already_exists",
            ) from exc
        except Exception:
            # Clean up newly written file so DB failure never leaves an orphan on disk.
            self._safe_unlink(owner_id, kb_id, stored.stored_filename)
            raise

        dispatched = self._dispatch_job(doc.id)
        # Bypass identity-map cache in case an inline runner updated the row in another session.
        refreshed = (
            self._docs.get_by_id_for_owner(doc.id, owner_id, populate_existing=True) or doc
        )
        return DocumentUploadResponse(
            document=DocumentResponse.model_validate(refreshed),
            job_dispatched=dispatched,
        )

    def list_documents(
        self,
        *,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        status_filter: str | None = None,
        source_type: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> DocumentListResponse:
        self._require_owned_kb(kb_id, owner_id)
        items, total = self._docs.list_by_kb_for_owner(
            kb_id,
            owner_id,
            status=status_filter,
            source_type=source_type,
            search=search,
            page=page,
            page_size=page_size,
        )
        return DocumentListResponse(
            items=[DocumentResponse.model_validate(doc) for doc in items],
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def get_document(self, doc_id: uuid.UUID, owner_id: uuid.UUID) -> DocumentResponse:
        doc = self._require_owned_document(doc_id, owner_id)
        return DocumentResponse.model_validate(doc)

    def get_status(self, doc_id: uuid.UUID, owner_id: uuid.UUID) -> DocumentStatusResponse:
        doc = self._require_owned_document(doc_id, owner_id)
        return DocumentStatusResponse.model_validate(doc)

    def list_chunks(
        self,
        doc_id: uuid.UUID,
        owner_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> DocumentChunkListResponse:
        self._require_owned_document(doc_id, owner_id)
        items, total = self._docs.list_chunks_for_owner(
            doc_id,
            owner_id,
            page=page,
            page_size=page_size,
        )
        return DocumentChunkListResponse(
            items=[DocumentChunkResponse.model_validate(chunk) for chunk in items],
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def retry_document(self, doc_id: uuid.UUID, owner_id: uuid.UUID) -> DocumentUploadResponse:
        doc = self._require_owned_document(doc_id, owner_id)
        stale_before = datetime.now(UTC) - timedelta(
            minutes=self._settings.stale_processing_timeout_minutes
        )
        reset = self._docs.reset_for_retry(doc.id, owner_id, stale_before=stale_before)
        if not reset:
            raise AppError(
                "Only failed or stale processing documents can be retried.",
                status_code=status.HTTP_409_CONFLICT,
                code="document_not_retryable",
            )
        dispatched = self._dispatch_job(doc.id)
        refreshed = (
            self._docs.get_by_id_for_owner(doc.id, owner_id, populate_existing=True) or doc
        )
        return DocumentUploadResponse(
            document=DocumentResponse.model_validate(refreshed),
            job_dispatched=dispatched,
        )

    def delete_document(self, doc_id: uuid.UUID, owner_id: uuid.UUID) -> None:
        deleted = self._docs.delete_for_owner(doc_id, owner_id)
        if deleted is None:
            raise AppError(
                "Document not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="document_not_found",
            )
        kb_id, stored_filename = deleted
        if kb_id is not None and stored_filename:
            self._safe_unlink(owner_id, kb_id, stored_filename)

    def _dispatch_job(self, doc_id: uuid.UUID) -> bool:
        try:
            return self._runner.submit(doc_id)
        except Exception as exc:
            logger.warning(
                "Failed to dispatch ingestion job for document_id=%s: %s",
                doc_id,
                exc.__class__.__name__,
            )
            self._docs.mark_failed(
                doc_id,
                error_message="Unable to schedule document processing. Please retry.",
            )
            return False

    def _safe_unlink(
        self, owner_id: uuid.UUID, kb_id: uuid.UUID, stored_filename: str
    ) -> None:
        try:
            self._storage.delete_file(owner_id, kb_id, stored_filename)
        except StorageError as exc:
            logger.warning(
                "Could not delete stored file for kb_id=%s: %s",
                kb_id,
                exc.__class__.__name__,
            )

    def _require_owned_kb(self, kb_id: uuid.UUID, owner_id: uuid.UUID) -> None:
        if self._kbs.get_by_id_for_owner(kb_id, owner_id) is None:
            raise AppError(
                "Knowledge base not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="knowledge_base_not_found",
            )

    def _require_owned_document(self, doc_id: uuid.UUID, owner_id: uuid.UUID) -> Document:
        doc = self._docs.get_by_id_for_owner(doc_id, owner_id)
        if doc is None:
            raise AppError(
                "Document not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="document_not_found",
            )
        return doc
