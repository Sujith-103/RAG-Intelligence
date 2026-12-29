"""API tests for Knowledge Base CRUD, validation, isolation, and cascade cleanup."""

from __future__ import annotations

import uuid
from typing import Annotated

from app.core.deps import get_knowledge_base_repository, get_knowledge_base_service
from app.models.document import ChunkEmbedding, Document, DocumentChunk
from app.models.user import User
from app.repositories.knowledge_base_repo import KnowledgeBaseRepository
from app.services.knowledge_base_service import KnowledgeBaseService
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session


def _register_and_headers(client: TestClient, email: str, name: str) -> tuple[dict[str, str], str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword99"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


def test_knowledge_base_endpoints_require_auth(client: TestClient) -> None:
    fake_id = uuid.uuid4()
    assert client.get("/api/v1/knowledge-bases").status_code == 401
    assert client.post("/api/v1/knowledge-bases", json={"name": "Docs"}).status_code == 401
    assert client.get(f"/api/v1/knowledge-bases/{fake_id}").status_code == 401
    assert (
        client.patch(f"/api/v1/knowledge-bases/{fake_id}", json={"name": "Updated"}).status_code
        == 401
    )
    assert client.delete(f"/api/v1/knowledge-bases/{fake_id}").status_code == 401


def test_knowledge_base_crud_and_validation(client: TestClient) -> None:
    headers, _ = _register_and_headers(client, "owner@example.com", "Owner User")

    # Empty list initially
    empty = client.get("/api/v1/knowledge-bases", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0}

    # Invalid blank name
    invalid = client.post(
        "/api/v1/knowledge-bases",
        headers=headers,
        json={"name": "   "},
    )
    assert invalid.status_code == 422

    # Create
    created = client.post(
        "/api/v1/knowledge-bases",
        headers=headers,
        json={"name": "  Engineering   Docs ", "description": "  Architecture notes "},
    )
    assert created.status_code == 201, created.text
    kb = created.json()
    assert kb["name"] == "Engineering Docs"
    assert kb["description"] == "Architecture notes"
    assert kb["document_count"] == 0
    kb_id = kb["id"]

    # Case-insensitive duplicate name rejected
    dup = client.post(
        "/api/v1/knowledge-bases",
        headers=headers,
        json={"name": "engineering docs"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "knowledge_base_name_exists"

    # List & Get
    listed = client.get("/api/v1/knowledge-bases", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    fetched = client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == kb_id

    # Update name & clear description
    updated = client.patch(
        f"/api/v1/knowledge-bases/{kb_id}",
        headers=headers,
        json={"name": "Platform Docs", "description": "   "},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Platform Docs"
    assert updated.json()["description"] is None

    # Update with explicit null name rejected
    bad_patch = client.patch(
        f"/api/v1/knowledge-bases/{kb_id}",
        headers=headers,
        json={"name": None},
    )
    assert bad_patch.status_code == 422

    # Delete
    deleted = client.delete(f"/api/v1/knowledge-bases/{kb_id}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=headers).status_code == 404


def test_knowledge_base_user_isolation(client: TestClient) -> None:
    alice_headers, _ = _register_and_headers(client, "alice-kb@example.com", "Alice")
    bob_headers, _ = _register_and_headers(client, "bob-kb@example.com", "Bob")

    alice_kb = client.post(
        "/api/v1/knowledge-bases",
        headers=alice_headers,
        json={"name": "Research"},
    ).json()
    kb_id = alice_kb["id"]

    # Bob may create a KB with the same name (scoped per owner).
    bob_kb = client.post(
        "/api/v1/knowledge-bases",
        headers=bob_headers,
        json={"name": "Research"},
    )
    assert bob_kb.status_code == 201

    # Bob cannot see, read, update, or delete Alice's KB.
    bob_list = client.get("/api/v1/knowledge-bases", headers=bob_headers).json()
    assert [item["id"] for item in bob_list["items"]] == [bob_kb.json()["id"]]
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}", headers=bob_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/knowledge-bases/{kb_id}",
            headers=bob_headers,
            json={"name": "Hijacked"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/knowledge-bases/{kb_id}", headers=bob_headers).status_code == 404


def test_knowledge_base_delete_cascades_and_triggers_file_cleanup(
    client: TestClient, sqlite_engine: Engine
) -> None:
    cleanup_calls: list[tuple[uuid.UUID, uuid.UUID, list[str]]] = []

    def fake_cleanup(
        owner_id: uuid.UUID, kb_id: uuid.UUID, stored_filenames: list[str]
    ) -> None:
        cleanup_calls.append((owner_id, kb_id, stored_filenames))

    def override_service(
        repo: Annotated[KnowledgeBaseRepository, Depends(get_knowledge_base_repository)],
    ) -> KnowledgeBaseService:
        return KnowledgeBaseService(repo, fake_cleanup)

    client.app.dependency_overrides[get_knowledge_base_service] = override_service  # type: ignore[attr-defined]
    try:
        headers, user_id_str = _register_and_headers(client, "clean@example.com", "Cleanup User")
        kb_id_str = client.post(
            "/api/v1/knowledge-bases",
            headers=headers,
            json={"name": "Files KB"},
        ).json()["id"]
        kb_id = uuid.UUID(kb_id_str)
        user_id = uuid.UUID(user_id_str)

        with Session(sqlite_engine) as session:
            assert session.get(User, user_id) is not None
            doc = Document(
                owner_id=user_id,
                knowledge_base_id=kb_id,
                title="Spec",
                original_filename="spec.pdf",
                stored_filename="uuid-spec.pdf",
                source_type="pdf",
                content_hash="a" * 64,
            )
            session.add(doc)
            session.flush()
            chunk = DocumentChunk(document_id=doc.id, chunk_index=0, content="chunk body")
            session.add(chunk)
            session.flush()
            session.add(
                ChunkEmbedding(
                    chunk_id=chunk.id,
                    model_name="BAAI/bge-small-en-v1.5",
                    dimensions=384,
                    embedding=[0.1] * 384,
                )
            )
            session.commit()

        # Verify document count is reflected on GET
        kb_detail = client.get(f"/api/v1/knowledge-bases/{kb_id_str}", headers=headers)
        assert kb_detail.status_code == 200
        assert kb_detail.json()["document_count"] == 1

        # Delete KB
        del_resp = client.delete(f"/api/v1/knowledge-bases/{kb_id_str}", headers=headers)
        assert del_resp.status_code == 204

        assert len(cleanup_calls) == 1
        assert cleanup_calls[0] == (user_id, kb_id, ["uuid-spec.pdf"])

        with Session(sqlite_engine) as session:
            assert session.execute(select(Document)).all() == []
            assert session.execute(select(DocumentChunk)).all() == []
            assert session.execute(select(ChunkEmbedding)).all() == []
    finally:
        client.app.dependency_overrides.pop(get_knowledge_base_service, None)  # type: ignore[attr-defined]
