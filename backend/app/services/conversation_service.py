"""Conversation management and RAG chat orchestration (sync JSON & SSE streaming)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.models.conversation import Conversation
from app.providers.llm import LLMMessage
from app.rag.citations import extract_and_validate_citations
from app.rag.prompts import INSUFFICIENT_CONTEXT_ANSWER
from app.repositories.conversation_repo import ConversationRepository
from app.retrieval.repository import RetrievalRepository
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
    MessageResponse,
)
from app.schemas.rag import RAGGenerationRequest
from app.services.memory_service import ConversationMemoryService
from app.services.rag_service import RAGOrchestrationService, compute_evidence_indicators

DEFAULT_CONVERSATION_TITLE = "New conversation"


def derive_conversation_title(question: str, *, max_chars: int = 60) -> str:
    """Deterministically build a concise title from the first user question (no LLM call)."""
    cleaned = " ".join(question.split()).strip()
    if not cleaned:
        return DEFAULT_CONVERSATION_TITLE
    if len(cleaned) <= max_chars:
        return cleaned
    cutoff = cleaned[:max_chars].rsplit(" ", 1)[0]
    title = cutoff if cutoff and len(cutoff) >= max_chars // 2 else cleaned[:max_chars]
    return f"{title.rstrip(' ,.;:')}..."


def _format_sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


class ConversationService:
    """Framework-independent conversation CRUD and conversation-aware RAG service."""

    def __init__(
        self,
        *,
        conv_repo: ConversationRepository,
        retrieval_repo: RetrievalRepository,
        rag_service: RAGOrchestrationService,
        settings: Settings,
        memory_service: ConversationMemoryService | None = None,
    ) -> None:
        self._convs = conv_repo
        self._retrieval_repo = retrieval_repo
        self._rag = rag_service
        self._settings = settings
        self._memory = memory_service

    def create(
        self, user_id: uuid.UUID, payload: ConversationCreate
    ) -> ConversationResponse:
        self._require_kb_access(payload.knowledge_base_id, user_id)
        title = payload.title or DEFAULT_CONVERSATION_TITLE
        conv = self._convs.create(
            user_id=user_id,
            knowledge_base_id=payload.knowledge_base_id,
            title=title,
        )
        return self._to_conv_response(conv, message_count=0)

    def list_all(
        self,
        user_id: uuid.UUID,
        *,
        include_archived: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> ConversationListResponse:
        rows, total = self._convs.list_for_owner(
            user_id,
            include_archived=include_archived,
            page=page,
            page_size=page_size,
        )
        items = [self._to_conv_response(conv, count) for conv, count in rows]
        return ConversationListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def get_detail(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        message_limit: int = 50,
    ) -> ConversationDetailResponse:
        conv = self._require_owned(conversation_id, user_id)
        messages, total = self._convs.list_messages(conv.id, page=1, page_size=message_limit)
        return ConversationDetailResponse(
            conversation=self._to_conv_response(conv, total),
            messages=[MessageResponse.model_validate(m) for m in messages],
            total_messages=total,
        )

    def update(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ConversationUpdate,
    ) -> ConversationResponse:
        conv = self._require_owned(conversation_id, user_id)
        updates = payload.model_dump(exclude_unset=True)
        if "knowledge_base_id" in updates and updates["knowledge_base_id"] is not None:
            self._require_kb_access(updates["knowledge_base_id"], user_id)
        if "title" in updates and updates["title"] is None:
            raise AppError(
                "Conversation title cannot be empty.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="validation_error",
            )
        updated = self._convs.update(conv, fields_to_update=updates) if updates else conv
        return self._to_conv_response(updated, self._convs.count_messages(updated.id))

    def delete(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> None:
        conv = self._require_owned(conversation_id, user_id)
        self._convs.delete(conv)

    def list_messages(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> MessageListResponse:
        conv = self._require_owned(conversation_id, user_id)
        items, total = self._convs.list_messages(conv.id, page=page, page_size=page_size)
        return MessageListResponse(
            items=[MessageResponse.model_validate(m) for m in items],
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def get_memory(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> MemoryStatusResponse:
        conv = self._require_owned(conversation_id, user_id)
        if self._memory is not None:
            status_obj = self._memory.get_status(conv)
            return MemoryStatusResponse(
                conversation_id=status_obj.conversation_id,
                summary=status_obj.summary,
                summary_up_to_message_id=status_obj.summary_up_to_message_id,
                total_messages=status_obj.total_messages,
            )
        return MemoryStatusResponse(
            conversation_id=conv.id,
            summary=conv.summary,
            summary_up_to_message_id=conv.summary_up_to_message_id,
            total_messages=self._convs.count_messages(conv.id),
        )

    async def summarize_memory(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        force: bool = False,
    ) -> MemoryStatusResponse:
        conv = self._require_owned(conversation_id, user_id)
        if self._memory is None:
            raise AppError(
                "Conversation memory summarization is not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="memory_unavailable",
            )
        res = await self._memory.summarize_older_messages(conv, force=force)
        return MemoryStatusResponse(
            conversation_id=res.conversation_id,
            summary=res.summary,
            summary_up_to_message_id=res.summary_up_to_message_id,
            total_messages=res.total_messages,
            summarized=res.summarized,
            reason=res.reason,
        )

    def clear_memory(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> MemoryStatusResponse:
        conv = self._require_owned(conversation_id, user_id)
        if self._memory is not None:
            res = self._memory.clear_memory(conv)
            return MemoryStatusResponse(
                conversation_id=res.conversation_id,
                summary=res.summary,
                summary_up_to_message_id=res.summary_up_to_message_id,
                total_messages=res.total_messages,
            )
        updated = self._convs.update(
            conv, fields_to_update={"summary": None, "summary_up_to_message_id": None}
        )
        return MemoryStatusResponse(
            conversation_id=updated.id,
            summary=None,
            summary_up_to_message_id=None,
            total_messages=self._convs.count_messages(updated.id),
        )

    async def send_message(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ConversationMessageRequest,
    ) -> ChatTurnResponse:
        """Execute non-streaming RAG turn; persist atomically only after generation succeeds."""
        conv = self._require_owned(conversation_id, user_id)
        kb_id = self._resolve_kb_id(conv, payload.knowledge_base_id, user_id)
        history = self._load_bounded_history(conv.id)

        rag_response = await self._rag.answer(
            kb_id=kb_id,
            user_id=user_id,
            request=RAGGenerationRequest(
                question=payload.question,
                strategy=payload.strategy,
                answer_mode=payload.answer_mode,
                top_k=payload.top_k,
                similarity_threshold=payload.similarity_threshold,
                document_ids=payload.document_ids,
                rerank=payload.rerank,
                mmr_diversity=payload.mmr_diversity,
            ),
            history=history,
            summary=conv.summary,
        )

        new_title = (
            derive_conversation_title(payload.question)
            if conv.title == DEFAULT_CONVERSATION_TITLE
            else None
        )
        updated_conv, user_msg, assistant_msg = self._convs.persist_chat_turn(
            conversation=conv,
            user_question=payload.question,
            assistant_answer=rag_response.answer,
            citations=rag_response.citations,
            model_used=rag_response.model,
            retrieval_strategy=rag_response.retrieval_strategy,
            retrieval_latency_ms=rag_response.retrieval_latency_ms,
            generation_latency_ms=rag_response.generation_latency_ms,
            insufficient_evidence=rag_response.insufficient_evidence,
            prompt_tokens=rag_response.usage.prompt_tokens if rag_response.usage else None,
            completion_tokens=(
                rag_response.usage.completion_tokens if rag_response.usage else None
            ),
            new_title=new_title,
        )
        msg_count = self._convs.count_messages(updated_conv.id)
        return ChatTurnResponse(
            conversation=self._to_conv_response(updated_conv, msg_count),
            user_message=MessageResponse.model_validate(user_msg),
            assistant_message=MessageResponse.model_validate(assistant_msg),
            answer_mode=rag_response.answer_mode,
            insufficient_evidence=rag_response.insufficient_evidence,
            unverified_citation_markers=rag_response.unverified_citation_markers,
            evidence_indicators=rag_response.evidence_indicators,
            provider=rag_response.provider,
            usage=rag_response.usage,
        )

    async def stream_message(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ConversationMessageRequest,
    ) -> AsyncIterator[str]:
        """Yield real SSE events: message_start, token, citation, message_complete, error."""
        try:
            conv = self._require_owned(conversation_id, user_id)
            kb_id = self._resolve_kb_id(conv, payload.knowledge_base_id, user_id)
            history = self._load_bounded_history(conv.id)
            prepared = self._rag.prepare(
                kb_id=kb_id,
                user_id=user_id,
                request=RAGGenerationRequest(
                    question=payload.question,
                    strategy=payload.strategy,
                    answer_mode=payload.answer_mode,
                    top_k=payload.top_k,
                    similarity_threshold=payload.similarity_threshold,
                    document_ids=payload.document_ids,
                    rerank=payload.rerank,
                    mmr_diversity=payload.mmr_diversity,
                ),
                history=history,
                summary=conv.summary,
            )
        except AppError as exc:
            yield _format_sse("error", {"code": exc.code, "message": exc.message})
            return

        insufficient = not prepared.context.sources
        yield _format_sse(
            "message_start",
            {
                "conversation_id": str(conv.id),
                "retrieval_strategy": prepared.retrieval.strategy,
                "retrieval_latency_ms": prepared.retrieval.latency_ms,
                "insufficient_evidence": insufficient,
            },
        )

        new_title = (
            derive_conversation_title(payload.question)
            if conv.title == DEFAULT_CONVERSATION_TITLE
            else None
        )

        if insufficient:
            updated_conv, user_msg, assistant_msg = self._convs.persist_chat_turn(
                conversation=conv,
                user_question=payload.question,
                assistant_answer=INSUFFICIENT_CONTEXT_ANSWER,
                citations=[],
                model_used=None,
                retrieval_strategy=prepared.retrieval.strategy,
                retrieval_latency_ms=prepared.retrieval.latency_ms,
                generation_latency_ms=0.0,
                insufficient_evidence=True,
                new_title=new_title,
            )
            msg_count = self._convs.count_messages(updated_conv.id)
            yield _format_sse(
                "message_complete",
                ChatTurnResponse(
                    conversation=self._to_conv_response(updated_conv, msg_count),
                    user_message=MessageResponse.model_validate(user_msg),
                    assistant_message=MessageResponse.model_validate(assistant_msg),
                    insufficient_evidence=True,
                ).model_dump(mode="json"),
            )
            return

        chunks: list[str] = []
        gen_start = time.perf_counter()
        try:
            async for token in self._rag.stream_tokens(prepared):
                chunks.append(token)
                yield _format_sse("token", {"text": token})
        except AppError as exc:
            yield _format_sse("error", {"code": exc.code, "message": exc.message})
            return
        except Exception:
            yield _format_sse(
                "error",
                {"code": "stream_error", "message": "Streaming response failed unexpectedly."},
            )
            return

        gen_ms = round((time.perf_counter() - gen_start) * 1000, 2)
        full_answer = "".join(chunks).strip()
        if not full_answer:
            yield _format_sse(
                "error",
                {
                    "code": "llm_invalid_response",
                    "message": "LLM provider returned an empty streamed response.",
                },
            )
            return

        verified_citations, unverified = extract_and_validate_citations(
            full_answer, prepared.context.sources
        )
        for cite in verified_citations:
            yield _format_sse("citation", cite.model_dump(mode="json"))

        try:
            updated_conv, user_msg, assistant_msg = self._convs.persist_chat_turn(
                conversation=conv,
                user_question=payload.question,
                assistant_answer=full_answer,
                citations=verified_citations,
                model_used=self._settings.llm_model,
                retrieval_strategy=prepared.retrieval.strategy,
                retrieval_latency_ms=prepared.retrieval.latency_ms,
                generation_latency_ms=gen_ms,
                insufficient_evidence=False,
                new_title=new_title,
            )
            msg_count = self._convs.count_messages(updated_conv.id)
        except Exception:
            yield _format_sse(
                "error",
                {"code": "persistence_error", "message": "Failed to save chat turn."},
            )
            return

        indicators = compute_evidence_indicators(
            citations=verified_citations,
            context_chunk_count=len(prepared.context.sources),
            insufficient_evidence=False,
            answer_text=full_answer,
        )
        yield _format_sse(
            "message_complete",
            ChatTurnResponse(
                conversation=self._to_conv_response(updated_conv, msg_count),
                user_message=MessageResponse.model_validate(user_msg),
                assistant_message=MessageResponse.model_validate(assistant_msg),
                answer_mode=prepared.answer_mode,
                insufficient_evidence=False,
                unverified_citation_markers=unverified,
                evidence_indicators=indicators,
                provider=self._settings.llm_provider,
            ).model_dump(mode="json"),
        )

    def _load_bounded_history(self, conversation_id: uuid.UUID) -> list[LLMMessage]:
        max_msgs = self._settings.chat_history_max_messages
        max_chars = self._settings.chat_history_max_chars
        if max_msgs <= 0 or max_chars <= 0:
            return []
        recent = self._convs.list_recent_history(conversation_id, limit=max_msgs)
        selected: list[LLMMessage] = []
        used_chars = 0
        # Walk backwards from most recent to enforce character budget without cutting new turns.
        for msg in reversed(recent):
            if msg.role not in ("user", "assistant"):
                continue
            length = len(msg.content)
            if selected and used_chars + length > max_chars:
                break
            content = msg.content[:max_chars] if length > max_chars else msg.content
            selected.append(LLMMessage(role=msg.role, content=content))
            used_chars += len(content)
        selected.reverse()
        return selected

    def _resolve_kb_id(
        self,
        conv: Conversation,
        override_kb_id: uuid.UUID | None,
        user_id: uuid.UUID,
    ) -> uuid.UUID:
        kb_id = override_kb_id or conv.knowledge_base_id
        if kb_id is None:
            raise AppError(
                "No knowledge base is linked to this conversation. Select one to continue.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="knowledge_base_required",
            )
        self._require_kb_access(kb_id, user_id)
        return kb_id

    def _require_kb_access(self, kb_id: uuid.UUID, user_id: uuid.UUID) -> None:
        if not self._retrieval_repo.user_can_access_knowledge_base(kb_id, user_id):
            raise AppError(
                "Knowledge base not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="knowledge_base_not_found",
            )

    def _require_owned(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> Conversation:
        conv = self._convs.get_by_id_for_owner(conversation_id, user_id)
        if conv is None:
            raise AppError(
                "Conversation not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="conversation_not_found",
            )
        return conv

    @staticmethod
    def _to_conv_response(conv: Conversation, message_count: int) -> ConversationResponse:
        return ConversationResponse(
            id=conv.id,
            user_id=conv.user_id,
            knowledge_base_id=conv.knowledge_base_id,
            title=conv.title,
            is_archived=conv.is_archived,
            mode=conv.mode,
            message_count=message_count,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
