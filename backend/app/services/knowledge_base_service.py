"""Application service for knowledge base management and safe cascade cleanup."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable

from fastapi import status
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.models.knowledge_base import KnowledgeBase
from app.repositories.knowledge_base_repo import KnowledgeBaseRepository
from app.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseListResponse,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdate,
)

logger = logging.getLogger(__name__)

# Invoked strictly after the DB delete transaction commits so a rollback never deletes live files.
FileCleanupCallback = Callable[[uuid.UUID, uuid.UUID, list[str]], None]


class KnowledgeBaseService:
    """Business logic for creating, reading, updating, and deleting knowledge bases."""

    def __init__(
        self,
        kb_repo: KnowledgeBaseRepository,
        file_cleanup_callback: FileCleanupCallback | None = None,
    ) -> None:
        self._kbs = kb_repo
        self._file_cleanup = file_cleanup_callback

    def create(
        self, owner_id: uuid.UUID, payload: KnowledgeBaseCreate
    ) -> KnowledgeBaseResponse:
        if self._kbs.get_by_name_for_owner(payload.name, owner_id) is not None:
            raise AppError(
                "A knowledge base with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
                code="knowledge_base_name_exists",
            )
        try:
            kb = self._kbs.create(
                owner_id=owner_id,
                name=payload.name,
                description=payload.description,
            )
        except IntegrityError as exc:
            raise AppError(
                "A knowledge base with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
                code="knowledge_base_name_exists",
            ) from exc
        return self._to_response(kb, document_count=0)

    def list_all(self, owner_id: uuid.UUID) -> KnowledgeBaseListResponse:
        rows = self._kbs.list_for_owner(owner_id)
        items = [self._to_response(kb, count) for kb, count in rows]
        return KnowledgeBaseListResponse(items=items, total=len(items))

    def get(self, kb_id: uuid.UUID, owner_id: uuid.UUID) -> KnowledgeBaseResponse:
        kb = self._require_owned(kb_id, owner_id)
        return self._to_response(kb, document_count=self._kbs.count_documents(kb.id))

    def update(
        self,
        kb_id: uuid.UUID,
        owner_id: uuid.UUID,
        payload: KnowledgeBaseUpdate,
    ) -> KnowledgeBaseResponse:
        kb = self._require_owned(kb_id, owner_id)
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            return self._to_response(kb, document_count=self._kbs.count_documents(kb.id))

        if "name" in updates and updates["name"] is None:
            raise AppError(
                "Knowledge base name cannot be empty.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="validation_error",
            )

        if "name" in updates:
            new_name = str(updates["name"])
            existing = self._kbs.get_by_name_for_owner(new_name, owner_id)
            if existing is not None and existing.id != kb.id:
                raise AppError(
                    "A knowledge base with this name already exists.",
                    status_code=status.HTTP_409_CONFLICT,
                    code="knowledge_base_name_exists",
                )

        try:
            updated = self._kbs.update(kb, fields_to_update=updates)
        except IntegrityError as exc:
            raise AppError(
                "A knowledge base with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
                code="knowledge_base_name_exists",
            ) from exc

        return self._to_response(updated, document_count=self._kbs.count_documents(updated.id))

    def delete(self, kb_id: uuid.UUID, owner_id: uuid.UUID) -> None:
        kb = self._require_owned(kb_id, owner_id)
        # Snapshot physical filenames before the DB cascade removes document rows.
        stored_filenames = self._kbs.list_stored_filenames(kb.id, owner_id)
        self._kbs.delete(kb)

        if self._file_cleanup is not None:
            try:
                self._file_cleanup(owner_id, kb_id, stored_filenames)
            except Exception as exc:
                # DB cascade already succeeded; log for orphan-file cleanup instead of failing 204.
                logger.warning(
                    "Post-delete file cleanup failed for knowledge_base_id=%s: %s",
                    kb_id,
                    exc.__class__.__name__,
                )

    def _require_owned(self, kb_id: uuid.UUID, owner_id: uuid.UUID) -> KnowledgeBase:
        kb = self._kbs.get_by_id_for_owner(kb_id, owner_id)
        if kb is None:
            raise AppError(
                "Knowledge base not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="knowledge_base_not_found",
            )
        return kb

    @staticmethod
    def _to_response(kb: KnowledgeBase, document_count: int) -> KnowledgeBaseResponse:
        return KnowledgeBaseResponse(
            id=kb.id,
            owner_id=kb.owner_id,
            name=kb.name,
            description=kb.description,
            document_count=document_count,
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )
