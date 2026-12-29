"""Conversation, message, and citation repository with strict owner scoping."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.conversation import Citation, Conversation, Message
from app.schemas.rag import CitationItem


class ConversationRepository:
    """Data access layer for persistent user-isolated chat sessions."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id_for_owner(
        self, conversation_id: uuid.UUID, user_id: uuid.UUID
    ) -> Conversation | None:
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def count_messages(self, conversation_id: uuid.UUID) -> int:
        stmt = select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
        return int(self._session.execute(stmt).scalar_one())

    def list_for_owner(
        self,
        user_id: uuid.UUID,
        *,
        include_archived: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[tuple[Conversation, int]], int]:
        conditions = [Conversation.user_id == user_id]
        if not include_archived:
            conditions.append(Conversation.is_archived.is_(False))

        count_stmt = select(func.count(Conversation.id)).where(*conditions)
        total = int(self._session.execute(count_stmt).scalar_one())

        offset = (page - 1) * page_size
        stmt = (
            select(Conversation, func.count(Message.id))
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .where(*conditions)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        rows = self._session.execute(stmt).all()
        return [(conv, int(count)) for conv, count in rows], total

    def list_messages(
        self,
        conversation_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Message], int]:
        count_stmt = select(func.count(Message.id)).where(
            Message.conversation_id == conversation_id
        )
        total = int(self._session.execute(count_stmt).scalar_one())

        offset = (page - 1) * page_size
        stmt = (
            select(Message)
            .options(selectinload(Message.citations))
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self._session.execute(stmt).scalars().all())
        return items, total

    def list_recent_history(
        self,
        conversation_id: uuid.UUID,
        *,
        limit: int,
    ) -> list[Message]:
        """Load the latest `limit` user/assistant messages in chronological order."""
        if limit <= 0:
            return []
        stmt = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.role.in_(("user", "assistant")),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        recent_desc = list(self._session.execute(stmt).scalars().all())
        recent_desc.reverse()
        return recent_desc

    def create(
        self,
        *,
        user_id: uuid.UUID,
        knowledge_base_id: uuid.UUID | None,
        title: str,
    ) -> Conversation:
        conv = Conversation(
            user_id=user_id,
            knowledge_base_id=knowledge_base_id,
            title=title[:255],
            mode="qa",
        )
        self._session.add(conv)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(conv)
        return conv

    def update(
        self,
        conv: Conversation,
        *,
        fields_to_update: dict[str, object],
    ) -> Conversation:
        for key, value in fields_to_update.items():
            setattr(conv, key, value)
        conv.updated_at = datetime.now(UTC)
        self._session.add(conv)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(conv)
        return conv

    def delete(self, conv: Conversation) -> None:
        self._session.delete(conv)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

    def persist_chat_turn(
        self,
        *,
        conversation: Conversation,
        user_question: str,
        assistant_answer: str,
        citations: list[CitationItem],
        model_used: str | None,
        retrieval_strategy: str,
        retrieval_latency_ms: float,
        generation_latency_ms: float,
        insufficient_evidence: bool,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        new_title: str | None = None,
    ) -> tuple[Conversation, Message, Message]:
        """Atomically persist user message, assistant message, and verified citations."""
        now = datetime.now(UTC)
        assistant_now = now + timedelta(microseconds=1)
        user_msg = Message(
            conversation_id=conversation.id,
            role="user",
            content=user_question,
            token_count=prompt_tokens if prompt_tokens is not None else max(
                1, (len(user_question) + 3) // 4
            ),
            created_at=now,
            updated_at=now,
        )
        assistant_msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=assistant_answer,
            token_count=completion_tokens if completion_tokens is not None else max(
                1, (len(assistant_answer) + 3) // 4
            ),
            model_used=model_used,
            retrieval_strategy=retrieval_strategy,
            retrieval_latency_ms=retrieval_latency_ms,
            generation_latency_ms=generation_latency_ms,
            insufficient_evidence=insufficient_evidence,
            created_at=assistant_now,
            updated_at=assistant_now,
        )
        self._session.add_all([user_msg, assistant_msg])
        try:
            self._session.flush()
            for cite in citations:
                self._session.add(
                    Citation(
                        message_id=assistant_msg.id,
                        chunk_id=cite.chunk_id,
                        document_id=cite.document_id,
                        citation_index=cite.citation_id,
                        excerpt=cite.excerpt,
                        score=cite.score,
                        page_number=cite.page_number,
                        section_heading=cite.section_heading,
                        document_title=cite.source_filename[:255],
                    )
                )
            if new_title:
                conversation.title = new_title[:255]
            conversation.updated_at = now
            self._session.add(conversation)
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

        self._session.refresh(conversation)
        self._session.refresh(user_msg)
        stmt = (
            select(Message)
            .options(selectinload(Message.citations))
            .where(Message.id == assistant_msg.id)
        )
        loaded_assistant = self._session.execute(stmt).scalar_one()
        return conversation, user_msg, loaded_assistant
