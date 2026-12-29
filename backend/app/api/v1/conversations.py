"""Conversation management and RAG chat endpoints (JSON and SSE streaming)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.core.deps import get_conversation_service, get_current_user
from app.core.rate_limit import build_rate_limit_key, enforce_rate_limit
from app.models.user import User
from app.schemas.conversation import (
    ChatTurnResponse,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationMessageRequest,
    ConversationResponse,
    ConversationUpdate,
    MemoryStatusResponse,
    MessageListResponse,
)
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _rate_limit_chat(request: Request, user_id: uuid.UUID) -> None:
    enforce_rate_limit(
        request.app.state.chat_rate_limiter,
        build_rate_limit_key("chat", request, user_id=user_id),
    )


def _rate_limit_memory(request: Request, user_id: uuid.UUID) -> None:
    enforce_rate_limit(
        request.app.state.memory_rate_limiter,
        build_rate_limit_key("memory", request, user_id=user_id),
    )


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new conversation linked to a knowledge base",
)
def create_conversation(
    payload: ConversationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    return service.create(current_user.id, payload)


@router.get(
    "",
    response_model=ConversationListResponse,
    summary="List the authenticated user's conversations",
)
def list_conversations(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
    include_archived: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ConversationListResponse:
    return service.list_all(
        current_user.id,
        include_archived=include_archived,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Retrieve conversation details and recent messages",
)
def get_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationDetailResponse:
    return service.get_detail(conversation_id, current_user.id)


@router.patch(
    "/{conversation_id}",
    response_model=ConversationResponse,
    summary="Rename, archive, or update a conversation",
)
def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    return service.update(conversation_id, current_user.id, payload)


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a conversation and its messages/citations",
)
def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> Response:
    service.delete(conversation_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{conversation_id}/messages",
    response_model=MessageListResponse,
    summary="List paginated messages and citations for a conversation",
)
def list_conversation_messages(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessageListResponse:
    return service.list_messages(
        conversation_id,
        current_user.id,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/{conversation_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send a RAG question and persist the completed turn (non-streaming)",
)
async def send_message(
    request: Request,
    conversation_id: uuid.UUID,
    payload: ConversationMessageRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ChatTurnResponse:
    _rate_limit_chat(request, current_user.id)
    return await service.send_message(conversation_id, current_user.id, payload)


@router.post(
    "/{conversation_id}/messages/stream",
    summary="Send a RAG question and stream the answer via Server-Sent Events (SSE)",
)
async def stream_message(
    request: Request,
    conversation_id: uuid.UUID,
    payload: ConversationMessageRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> StreamingResponse:
    _rate_limit_chat(request, current_user.id)
    return StreamingResponse(
        service.stream_message(conversation_id, current_user.id, payload),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/{conversation_id}/memory",
    response_model=MemoryStatusResponse,
    summary="Retrieve persisted long-term summary for a conversation",
)
def get_conversation_memory(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> MemoryStatusResponse:
    return service.get_memory(conversation_id, current_user.id)


@router.post(
    "/{conversation_id}/memory/summarize",
    response_model=MemoryStatusResponse,
    summary="Idempotently summarize older messages into conversation memory",
)
async def summarize_conversation_memory(
    request: Request,
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
    force: Annotated[bool, Query()] = False,
) -> MemoryStatusResponse:
    _rate_limit_memory(request, current_user.id)
    return await service.summarize_memory(conversation_id, current_user.id, force=force)


@router.delete(
    "/{conversation_id}/memory",
    response_model=MemoryStatusResponse,
    summary="Clear persisted conversation summary without deleting message history",
)
def clear_conversation_memory(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> MemoryStatusResponse:
    return service.clear_memory(conversation_id, current_user.id)
