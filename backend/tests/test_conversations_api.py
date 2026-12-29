"""API tests for conversations, persistent messages, citations, isolation, and SSE streaming."""

from __future__ import annotations

import json
import uuid
from typing import Annotated

from app.core.config import Settings
from app.core.deps import (
    get_app_settings,
    get_conversation_repository,
    get_query_embedding_service,
    get_retrieval_repository,
    get_retrieval_service,
)
from app.core.deps import get_conversation_service as get_conv_svc
from app.models.conversation import Citation, Conversation, Message
from app.models.document import Document, DocumentChunk
from app.models.knowledge_base import KnowledgeBase
from app.providers.llm import LLMMessage, LLMProvider, LLMResponse
from app.providers.llm_errors import LLMTimeoutError
from app.repositories.conversation_repo import ConversationRepository
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.schemas.retrieval import RetrievalChunkResult
from app.services.conversation_service import ConversationService, derive_conversation_title
from app.services.rag_service import RAGOrchestrationService
from app.services.retrieval_service import UnifiedRetrievalService
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session


class _StubLLM(LLMProvider):
    def __init__(self, reply: str = "Hybrid search combines dense and keyword [1].", error=None):  # type: ignore[no-untyped-def]
        self.reply = reply
        self.error = error
        self.seen_histories: list[list[LLMMessage]] = []

    @property
    def provider_name(self) -> str:
        return "groq"

    @property
    def model_name(self) -> str:
        return "llama-3.3-70b-versatile"

    async def generate(self, messages, *, temperature=0.2, max_tokens=None):  # type: ignore[no-untyped-def]
        _ = (temperature, max_tokens)
        self.seen_histories.append(list(messages))
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=self.reply,
            model=self.model_name,
            provider=self.provider_name,
            prompt_tokens=60,
            completion_tokens=15,
            latency_ms=10.0,
        )

    async def stream(self, messages, *, temperature=0.2, max_tokens=None):  # type: ignore[no-untyped-def]
        _ = (temperature, max_tokens)
        self.seen_histories.append(list(messages))
        if self.error is not None:
            raise self.error
        for part in ("Hybrid search ", "uses RRF [1]."):
            yield part


class _StubRetrievalRepo(RetrievalRepository):
    def __init__(self, real_repo: RetrievalRepository, rows: list[RetrievalChunkResult]) -> None:
        self._real = real_repo
        self._rows = rows

    def user_can_access_knowledge_base(self, kb_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        return self._real.user_can_access_knowledge_base(kb_id, user_id)

    def search_dense(self, **kwargs):  # type: ignore[no-untyped-def]
        return self._rows[: kwargs["top_k"]]

    def search_keyword(self, **kwargs):  # type: ignore[no-untyped-def]
        return self._rows[: kwargs["top_k"]]


def _register_and_kb(
    client: TestClient, email: str, name: str, kb_name: str = "Docs KB"
) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword99"},
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    kb = client.post("/api/v1/knowledge-bases", headers=headers, json={"name": kb_name})
    assert kb.status_code == 201, kb.text
    return headers, kb.json()["id"]


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = ""
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_line = line[5:].strip()
        if event_name and data_line:
            events.append((event_name, json.loads(data_line)))
    return events


def _install_stubs(
    client: TestClient, sqlite_engine: Engine, kb_id: str, llm: _StubLLM
) -> None:
    with Session(sqlite_engine) as session:
        kb = session.get(KnowledgeBase, uuid.UUID(kb_id))
        assert kb is not None
        doc = Document(
            owner_id=kb.owner_id,
            knowledge_base_id=kb.id,
            title="rag_arch",
            original_filename="rag_arch.pdf",
            source_type="pdf",
            content_hash=uuid.uuid4().hex * 2,
            status="indexed",
            page_count=4,
            chunk_count=1,
        )
        session.add(doc)
        session.flush()
        db_chunk = DocumentChunk(
            document_id=doc.id,
            chunk_index=0,
            content="RRF merges dense and keyword rankings deterministically.",
            page_number=4,
            section_heading="Hybrid Search",
            token_count=10,
        )
        session.add(db_chunk)
        session.commit()
        doc_id = doc.id
        chunk_id = db_chunk.id

    chunk = RetrievalChunkResult(
        chunk_id=chunk_id,
        document_id=doc_id,
        knowledge_base_id=uuid.UUID(kb_id),
        chunk_index=0,
        content="RRF merges dense and keyword rankings deterministically.",
        score=0.92,
        distance=0.08,
        source_filename="rag_arch.pdf",
        page_number=4,
        section_heading="Hybrid Search",
        token_count=10,
        retrieval_method="dense",
    )

    def _override(
        conv_repo: Annotated[ConversationRepository, Depends(get_conversation_repository)],
        real_repo: Annotated[RetrievalRepository, Depends(get_retrieval_repository)],
        q_svc: Annotated[QueryEmbeddingService, Depends(get_query_embedding_service)],
        settings: Annotated[Settings, Depends(get_app_settings)],
    ) -> ConversationService:
        stub_repo = _StubRetrievalRepo(real_repo, [chunk])
        retrieval = UnifiedRetrievalService(
            retrieval_repo=stub_repo,
            query_embedding_service=q_svc,
            settings=settings,
        )
        rag = RAGOrchestrationService(
            retrieval_service=retrieval,
            llm_provider=llm,
            settings=settings,
        )
        return ConversationService(
            conv_repo=conv_repo,
            retrieval_repo=stub_repo,
            rag_service=rag,
            settings=settings,
        )

    client.app.dependency_overrides[get_conv_svc] = _override  # type: ignore[attr-defined]
    _ = get_retrieval_service


def test_derive_conversation_title_is_deterministic() -> None:
    assert derive_conversation_title("  How does RRF work?  ") == "How does RRF work?"
    long_q = "Can you explain in detail how Reciprocal Rank Fusion handles ties across strategies?"
    title = derive_conversation_title(long_q, max_chars=40)
    assert title.endswith("...")
    assert len(title) <= 44


def test_conversation_crud_isolation_and_cascade_delete(
    client: TestClient, sqlite_engine: Engine
) -> None:
    fake_id = uuid.uuid4()
    assert client.get("/api/v1/conversations").status_code == 401
    assert client.get(f"/api/v1/conversations/{fake_id}").status_code == 401

    alice_h, alice_kb = _register_and_kb(client, "alice-c@example.com", "Alice")
    bob_h, _ = _register_and_kb(client, "bob-c@example.com", "Bob", kb_name="Bob KB")

    # Bob cannot create a conversation bound to Alice's KB.
    assert (
        client.post(
            "/api/v1/conversations",
            headers=bob_h,
            json={"knowledge_base_id": alice_kb},
        ).status_code
        == 404
    )

    created = client.post(
        "/api/v1/conversations",
        headers=alice_h,
        json={"knowledge_base_id": alice_kb},
    )
    assert created.status_code == 201
    conv_id = created.json()["id"]
    assert created.json()["title"] == "New conversation"

    # Cross-user isolation
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=bob_h).status_code == 404
    assert (
        client.patch(
            f"/api/v1/conversations/{conv_id}",
            headers=bob_h,
            json={"title": "Hijacked"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/conversations/{conv_id}", headers=bob_h).status_code == 404

    # Rename & archive filtering
    renamed = client.patch(
        f"/api/v1/conversations/{conv_id}",
        headers=alice_h,
        json={"title": "RAG Study", "is_archived": True},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "RAG Study"
    assert renamed.json()["is_archived"] is True

    active_list = client.get("/api/v1/conversations", headers=alice_h).json()
    assert active_list["total"] == 0
    all_list = client.get("/api/v1/conversations?include_archived=true", headers=alice_h).json()
    assert all_list["total"] == 1

    # Delete cascades messages & citations
    assert client.delete(f"/api/v1/conversations/{conv_id}", headers=alice_h).status_code == 204
    with Session(sqlite_engine) as session:
        assert session.get(Conversation, uuid.UUID(conv_id)) is None
        assert session.execute(select(Message)).all() == []
        assert session.execute(select(Citation)).all() == []


def test_chat_turn_persistence_history_and_failure_safety(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers, kb_id = _register_and_kb(client, "chat@example.com", "Chatter")
    conv_id = client.post(
        "/api/v1/conversations", headers=headers, json={"knowledge_base_id": kb_id}
    ).json()["id"]

    llm = _StubLLM()
    _install_stubs(client, sqlite_engine, kb_id, llm)
    try:
        turn1 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            headers=headers,
            json={"question": "How does hybrid search work?", "strategy": "hybrid"},
        )
        assert turn1.status_code == 201, turn1.text
        body1 = turn1.json()
        # First question auto-titles conversation deterministically.
        assert body1["conversation"]["title"] == "How does hybrid search work?"
        assert body1["conversation"]["message_count"] == 2
        assert len(body1["assistant_message"]["citations"]) == 1
        assert body1["assistant_message"]["citations"][0]["document_title"] == "rag_arch.pdf"

        # Second turn includes bounded history in LLM messages.
        turn2 = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            headers=headers,
            json={"question": "Tell me more about RRF."},
        )
        assert turn2.status_code == 201
        second_roles = [m.role for m in llm.seen_histories[1]]
        assert second_roles == ["system", "user", "assistant", "user"]

        # Paginated messages
        msgs = client.get(
            f"/api/v1/conversations/{conv_id}/messages?page=1&page_size=2",
            headers=headers,
        ).json()
        assert msgs["total"] == 4
        assert len(msgs["items"]) == 2
        assert msgs["has_more"] is True

        # Failed LLM generation must NOT persist partial/corrupted messages.
        llm.error = LLMTimeoutError("Upstream timed out.")
        failed = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            headers=headers,
            json={"question": "This should fail safely."},
        )
        assert failed.status_code == 504
        with Session(sqlite_engine) as session:
            count = len(list(session.execute(select(Message)).scalars()))
            assert count == 4
    finally:
        client.app.dependency_overrides.pop(get_conv_svc, None)  # type: ignore[attr-defined]


def test_sse_streaming_emits_protocol_events_and_persists(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers, kb_id = _register_and_kb(client, "stream@example.com", "Streamer")
    conv_id = client.post(
        "/api/v1/conversations", headers=headers, json={"knowledge_base_id": kb_id}
    ).json()["id"]

    llm = _StubLLM()
    _install_stubs(client, sqlite_engine, kb_id, llm)
    try:
        resp = client.post(
            f"/api/v1/conversations/{conv_id}/messages/stream",
            headers=headers,
            json={"question": "Explain hybrid search", "strategy": "dense"},
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]

        events = _parse_sse(resp.text)
        names = [name for name, _ in events]
        assert names[0] == "message_start"
        assert "token" in names
        assert "citation" in names
        assert names[-1] == "message_complete"

        tokens = "".join(str(data["text"]) for name, data in events if name == "token")
        assert tokens == "Hybrid search uses RRF [1]."
        complete_data = events[-1][1]
        assert complete_data["assistant_message"]["citations"][0]["page_number"] == 4  # type: ignore[index]

        # Stream error emits event: error without persisting
        llm.error = LLMTimeoutError("Stream timed out.")
        err_resp = client.post(
            f"/api/v1/conversations/{conv_id}/messages/stream",
            headers=headers,
            json={"question": "Trigger timeout"},
        )
        err_events = _parse_sse(err_resp.text)
        assert err_events[-1][0] == "error"
        assert err_events[-1][1]["code"] == "llm_timeout"
        detail = client.get(f"/api/v1/conversations/{conv_id}", headers=headers).json()
        assert detail["total_messages"] == 2
    finally:
        client.app.dependency_overrides.pop(get_conv_svc, None)  # type: ignore[attr-defined]
