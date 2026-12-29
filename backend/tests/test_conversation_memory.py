"""Unit and API tests for Milestones 5.3 & 5.4: memory summarization and user settings."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from app.core.config import Settings
from app.core.deps import (
    get_conversation_repository,
    get_query_embedding_service,
    get_retrieval_repository,
    get_retrieval_service,
)
from app.core.deps import get_conversation_service as get_conv_svc
from app.models.conversation import Conversation, Message
from app.providers.llm import LLMMessage, LLMProvider, LLMResponse
from app.providers.llm_errors import LLMTimeoutError
from app.repositories.conversation_repo import ConversationRepository
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.services.conversation_service import ConversationService
from app.services.memory_service import ConversationMemoryService
from app.services.rag_service import RAGOrchestrationService
from app.services.retrieval_service import UnifiedRetrievalService
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session


class _SummaryLLM(LLMProvider):
    def __init__(self, reply: str = "User discussed hybrid search.", error=None) -> None:  # type: ignore[no-untyped-def]
        self.reply = reply
        self.error = error
        self.calls: list[list[LLMMessage]] = []

    @property
    def provider_name(self) -> str:
        return "groq"

    @property
    def model_name(self) -> str:
        return "llama-3.3-70b-versatile"

    async def generate(self, messages, *, temperature=0.2, max_tokens=None):  # type: ignore[no-untyped-def]
        _ = (temperature, max_tokens)
        self.calls.append(list(messages))
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=self.reply,
            model=self.model_name,
            provider=self.provider_name,
            prompt_tokens=40,
            completion_tokens=10,
            latency_ms=4.0,
        )

    async def stream(self, messages, *, temperature=0.2, max_tokens=None):  # type: ignore[no-untyped-def]
        _ = (messages, temperature, max_tokens)
        yield self.reply


def _register_and_kb(client: TestClient, email: str, name: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword99"},
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    kb = client.post("/api/v1/knowledge-bases", headers=headers, json={"name": "Memory KB"})
    assert kb.status_code == 201, kb.text
    return headers, kb.json()["id"]


def _seed_messages(session: Session, conv_id: uuid.UUID, count: int, start_offset: int = 0) -> None:
    base = datetime(2026, 12, 24, 10, 0, 0, tzinfo=UTC)
    for i in range(count):
        idx = start_offset + i
        ts = base + timedelta(seconds=idx)
        role = "user" if idx % 2 == 0 else "assistant"
        session.add(
            Message(
                conversation_id=conv_id,
                role=role,
                content=f"Turn {idx + 1} content about RAG architecture.",
                token_count=8,
                created_at=ts,
                updated_at=ts,
            )
        )
    session.commit()


def test_memory_service_threshold_idempotency_failure_and_clear(
    sqlite_engine: Engine,
) -> None:
    settings = Settings(
        memory_summarization_enabled=True,
        memory_summary_trigger_messages=6,
        chat_history_max_messages=2,
    )
    llm = _SummaryLLM("Key facts from earlier turns.")

    async def _run() -> None:
        with Session(sqlite_engine) as session:
            from app.models.user import User

            user = User(email="mem@example.com", full_name="Mem User", password_hash="x")
            session.add(user)
            session.flush()
            conv = Conversation(user_id=user.id, title="Memory Test")
            session.add(conv)
            session.flush()
            _seed_messages(session, conv.id, 4)

            repo = ConversationRepository(session)
            svc = ConversationMemoryService(conv_repo=repo, llm_provider=llm, settings=settings)

            # Below threshold: no LLM call.
            s1 = await svc.summarize_older_messages(conv)
            assert s1.summarized is False
            assert s1.reason == "below_threshold"
            assert len(llm.calls) == 0

            # Reach threshold (6 total, keep 2 recent -> summarize first 4).
            _seed_messages(session, conv.id, 2, start_offset=4)
            s2 = await svc.summarize_older_messages(conv)
            assert s2.summarized is True
            assert s2.summary == "Key facts from earlier turns."
            assert s2.summary_up_to_message_id is not None
            assert len(llm.calls) == 1

            # Re-running without new older messages skips LLM call.
            s3 = await svc.summarize_older_messages(conv)
            assert s3.summarized is False
            assert s3.reason == "already_up_to_date"
            assert len(llm.calls) == 1

            # LLM failure preserves previous summary and messages.
            _seed_messages(session, conv.id, 2, start_offset=6)
            llm.error = LLMTimeoutError("provider timeout")
            s4 = await svc.summarize_older_messages(conv)
            assert s4.summarized is False
            assert s4.reason == "provider_error"
            assert s4.summary == "Key facts from earlier turns."
            assert repo.count_messages(conv.id) == 8

            # Clear removes summary only, keeping all 8 messages.
            cleared = svc.clear_memory(conv)
            assert cleared.summary is None
            assert cleared.summary_up_to_message_id is None
            assert cleared.total_messages == 8

    asyncio.run(_run())


def test_memory_endpoints_auth_isolation_and_lifecycle(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers_a, kb_a = _register_and_kb(client, "alice_mem@example.com", "Alice")
    headers_b, _ = _register_and_kb(client, "bob_mem@example.com", "Bob")

    conv_resp = client.post(
        "/api/v1/conversations",
        headers=headers_a,
        json={"knowledge_base_id": kb_a, "title": "Alice Thread"},
    )
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]

    with Session(sqlite_engine) as session:
        _seed_messages(session, uuid.UUID(conv_id), 6)

    llm = _SummaryLLM("Alice discussed pgvector HNSW.")
    settings = Settings(
        memory_summarization_enabled=True,
        memory_summary_trigger_messages=4,
        chat_history_max_messages=2,
    )

    def _override_conv(
        conv_repo: Annotated[ConversationRepository, Depends(get_conversation_repository)],
        retrieval_svc: Annotated[UnifiedRetrievalService, Depends(get_retrieval_service)],
    ) -> ConversationService:
        mem_svc = ConversationMemoryService(
            conv_repo=conv_repo, llm_provider=llm, settings=settings
        )
        rag = RAGOrchestrationService(
            retrieval_service=retrieval_svc, llm_provider=llm, settings=settings
        )
        return ConversationService(
            conv_repo=conv_repo,
            retrieval_repo=RetrievalRepository(conv_repo._session),  # noqa: SLF001
            rag_service=rag,
            settings=settings,
            memory_service=mem_svc,
        )

    client.app.dependency_overrides[get_conv_svc] = _override_conv  # type: ignore[attr-defined]
    client.app.dependency_overrides[get_query_embedding_service] = (  # type: ignore[attr-defined]
        lambda: QueryEmbeddingService(None)  # type: ignore[arg-type]
    )

    try:
        assert client.get(f"/api/v1/conversations/{conv_id}/memory").status_code == 401
        assert (
            client.get(f"/api/v1/conversations/{conv_id}/memory", headers=headers_b).status_code
            == 404
        )

        sum_resp = client.post(
            f"/api/v1/conversations/{conv_id}/memory/summarize",
            headers=headers_a,
        )
        assert sum_resp.status_code == 200, sum_resp.text
        assert sum_resp.json()["summarized"] is True
        assert sum_resp.json()["summary"] == "Alice discussed pgvector HNSW."

        get_resp = client.get(f"/api/v1/conversations/{conv_id}/memory", headers=headers_a)
        assert get_resp.status_code == 200
        assert get_resp.json()["summary"] == "Alice discussed pgvector HNSW."

        del_resp = client.delete(f"/api/v1/conversations/{conv_id}/memory", headers=headers_a)
        assert del_resp.status_code == 200
        assert del_resp.json()["summary"] is None
        assert del_resp.json()["total_messages"] == 6
    finally:
        for key in (
            get_conv_svc,
            get_query_embedding_service,
            get_retrieval_repository,
        ):
            client.app.dependency_overrides.pop(key, None)  # type: ignore[attr-defined]


def test_user_settings_persist_phase5_rag_defaults(client: TestClient) -> None:
    headers, _ = _register_and_kb(client, "settings_p5@example.com", "Settings User")
    patch = client.patch(
        "/api/v1/auth/me/settings",
        headers=headers,
        json={
            "default_answer_mode": "compare",
            "default_rerank_enabled": True,
            "default_response_length": "comprehensive",
        },
    )
    assert patch.status_code == 200, patch.text
    s = patch.json()["settings_json"]
    assert s["default_answer_mode"] == "compare"
    assert s["default_rerank_enabled"] is True
    assert s["default_response_length"] == "comprehensive"

    bad = client.patch(
        "/api/v1/auth/me/settings",
        headers=headers,
        json={"default_answer_mode": "invalid_mode"},
    )
    assert bad.status_code == 422
