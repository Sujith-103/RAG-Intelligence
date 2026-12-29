"""Unified knowledge-base search and retrieval endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.deps import get_current_user, get_retrieval_service
from app.core.rate_limit import build_rate_limit_key, enforce_rate_limit
from app.models.user import User
from app.schemas.retrieval import RetrievalResponse, SearchRequest
from app.services.retrieval_service import UnifiedRetrievalService

router = APIRouter(tags=["retrieval"])


@router.post(
    "/knowledge-bases/{kb_id}/search",
    response_model=RetrievalResponse,
    summary="Search authorized chunks in a knowledge base using dense, keyword, or hybrid RRF",
)
def search_knowledge_base(
    request: Request,
    kb_id: uuid.UUID,
    payload: SearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UnifiedRetrievalService, Depends(get_retrieval_service)],
) -> RetrievalResponse:
    enforce_rate_limit(
        request.app.state.search_rate_limiter,
        build_rate_limit_key("search", request, user_id=current_user.id),
    )
    return service.search_knowledge_base(
        kb_id=kb_id,
        user_id=current_user.id,
        payload=payload,
    )
