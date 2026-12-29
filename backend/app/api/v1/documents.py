"""Document upload, listing, status, chunk preview, retry, and deletion endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status

from app.core.deps import get_current_user, get_document_service
from app.core.rate_limit import build_rate_limit_key, enforce_rate_limit
from app.models.user import User
from app.schemas.document import (
    DocumentChunkListResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentStatus,
    DocumentStatusResponse,
    DocumentUploadResponse,
)
from app.services.document_service import DocumentService

router = APIRouter(tags=["documents"])


def _rate_limit_upload(request: Request, scope: str, user_id: uuid.UUID) -> None:
    limiter = request.app.state.upload_rate_limiter
    enforce_rate_limit(limiter, build_rate_limit_key(scope, request, user_id=user_id))


@router.post(
    "/knowledge-bases/{kb_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a PDF, DOCX, TXT, or Markdown document for ingestion",
)
def upload_document(
    request: Request,
    kb_id: uuid.UUID,
    file: Annotated[UploadFile, File(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentUploadResponse:
    _rate_limit_upload(request, "upload", current_user.id)
    try:
        return service.upload_document(
            owner_id=current_user.id,
            kb_id=kb_id,
            filename=file.filename,
            file_stream=file.file,
        )
    finally:
        file.file.close()


@router.get(
    "/knowledge-bases/{kb_id}/documents",
    response_model=DocumentListResponse,
    summary="List documents in a knowledge base with pagination and filtering",
)
def list_kb_documents(
    kb_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
    status_filter: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    source_type: Annotated[str | None, Query(pattern="^(pdf|docx|txt|md)$")] = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentListResponse:
    return service.list_documents(
        owner_id=current_user.id,
        kb_id=kb_id,
        status_filter=status_filter,
        source_type=source_type,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/documents/{doc_id}",
    response_model=DocumentResponse,
    summary="Retrieve metadata and processing status for a document",
)
def get_document(
    doc_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentResponse:
    return service.get_document(doc_id, current_user.id)


@router.get(
    "/documents/{doc_id}/status",
    response_model=DocumentStatusResponse,
    summary="Lightweight polling endpoint for document processing status",
)
def get_document_status(
    doc_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentStatusResponse:
    return service.get_status(doc_id, current_user.id)


@router.get(
    "/documents/{doc_id}/chunks",
    response_model=DocumentChunkListResponse,
    summary="List paginated extracted chunks and metadata for a document",
)
def list_document_chunks(
    doc_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentChunkListResponse:
    return service.list_chunks(
        doc_id,
        current_user.id,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/documents/{doc_id}/retry",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry ingestion for a failed or stale processing document",
)
def retry_document(
    request: Request,
    doc_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentUploadResponse:
    _rate_limit_upload(request, "retry", current_user.id)
    return service.retry_document(doc_id, current_user.id)


@router.delete(
    "/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document, its chunks/embeddings, and stored file",
)
def delete_document(
    doc_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> Response:
    service.delete_document(doc_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
