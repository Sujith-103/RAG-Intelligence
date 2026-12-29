"""Knowledge base management endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.deps import get_current_user, get_knowledge_base_service
from app.models.user import User
from app.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseListResponse,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdate,
)
from app.services.knowledge_base_service import KnowledgeBaseService

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge-bases"])


@router.post(
    "",
    response_model=KnowledgeBaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new knowledge base",
)
def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> KnowledgeBaseResponse:
    return service.create(current_user.id, payload)


@router.get(
    "",
    response_model=KnowledgeBaseListResponse,
    summary="List the authenticated user's knowledge bases",
)
def list_knowledge_bases(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> KnowledgeBaseListResponse:
    return service.list_all(current_user.id)


@router.get(
    "/{kb_id}",
    response_model=KnowledgeBaseResponse,
    summary="Get a knowledge base by ID",
)
def get_knowledge_base(
    kb_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> KnowledgeBaseResponse:
    return service.get(kb_id, current_user.id)


@router.patch(
    "/{kb_id}",
    response_model=KnowledgeBaseResponse,
    summary="Update a knowledge base",
)
def update_knowledge_base(
    kb_id: uuid.UUID,
    payload: KnowledgeBaseUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> KnowledgeBaseResponse:
    return service.update(kb_id, current_user.id, payload)


@router.delete(
    "/{kb_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a knowledge base and cascade its documents",
)
def delete_knowledge_base(
    kb_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> Response:
    service.delete(kb_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
