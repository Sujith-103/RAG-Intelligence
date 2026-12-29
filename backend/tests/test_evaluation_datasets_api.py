"""API tests for Milestone 6.1 evaluation datasets, cases, import/export, and isolation."""

from __future__ import annotations

import json
import uuid

from app.models.document import Document, DocumentChunk
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session


def _register_and_kb(
    client: TestClient, email: str, name: str, kb_name: str = "Eval KB"
) -> tuple[dict[str, str], str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword99"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}
    kb = client.post("/api/v1/knowledge-bases", headers=headers, json={"name": kb_name})
    assert kb.status_code == 201, kb.text
    return headers, kb.json()["id"], user_id


def _seed_doc_and_chunk(
    engine: Engine, *, owner_id: str, kb_id: str, title: str = "rag.pdf"
) -> tuple[str, str]:
    doc_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    with Session(engine) as session:
        session.add(
            Document(
                id=doc_id,
                owner_id=uuid.UUID(owner_id),
                knowledge_base_id=uuid.UUID(kb_id),
                title=title,
                original_filename=title,
                source_type="pdf",
                content_hash=uuid.uuid4().hex,
                status="indexed",
            )
        )
        session.flush()
        session.add(
            DocumentChunk(
                id=chunk_id,
                document_id=doc_id,
                chunk_index=0,
                content="Reciprocal rank fusion merges dense and keyword rankings.",
                token_count=9,
            )
        )
        session.commit()
    return str(doc_id), str(chunk_id)


def test_dataset_and_case_crud_auth_and_isolation(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers_a, kb_a, uid_a = _register_and_kb(client, "eval_a@example.com", "Alice")
    headers_b, kb_b, uid_b = _register_and_kb(client, "eval_b@example.com", "Bob")

    doc_a, chunk_a = _seed_doc_and_chunk(sqlite_engine, owner_id=uid_a, kb_id=kb_a)
    doc_b, _ = _seed_doc_and_chunk(sqlite_engine, owner_id=uid_b, kb_id=kb_b, title="bob.pdf")

    # Requires auth
    assert client.get("/api/v1/evaluations/datasets").status_code == 401

    # Cannot link dataset to another user's KB
    bad_kb = client.post(
        "/api/v1/evaluations/datasets",
        headers=headers_a,
        json={"name": "Cross KB", "knowledge_base_id": kb_b},
    )
    assert bad_kb.status_code == 404

    # Create valid dataset
    ds_resp = client.post(
        "/api/v1/evaluations/datasets",
        headers=headers_a,
        json={
            "name": "Core Retrieval Eval",
            "description": "Golden set",
            "knowledge_base_id": kb_a,
        },
    )
    assert ds_resp.status_code == 201, ds_resp.text
    ds_id = ds_resp.json()["id"]
    assert ds_resp.json()["case_count"] == 0

    # Cross-user isolation on dataset endpoints
    assert client.get(f"/api/v1/evaluations/datasets/{ds_id}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/v1/evaluations/datasets/{ds_id}",
            headers=headers_b,
            json={"name": "Hijack"},
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/evaluations/datasets/{ds_id}", headers=headers_b).status_code == 404
    )

    # Rejects referencing another user's document ID
    bad_case = client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/cases",
        headers=headers_a,
        json={"question": "Probe Bob doc?", "expected_document_ids": [doc_b]},
    )
    assert bad_case.status_code == 422

    # Add valid case referencing Alice's doc and chunk
    case_resp = client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/cases",
        headers=headers_a,
        json={
            "question": "How does RRF work?",
            "expected_answer": "It merges dense and keyword rankings.",
            "expected_document_ids": [doc_a],
            "expected_chunk_ids": [chunk_a],
            "expected_source_references": ["rag.pdf"],
            "tags": ["hybrid", "rrf"],
            "metadata": {"difficulty": "easy"},
        },
    )
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["id"]

    # Update case and dataset metadata
    upd_ds = client.patch(
        f"/api/v1/evaluations/datasets/{ds_id}",
        headers=headers_a,
        json={"name": "Core Eval v2"},
    )
    assert upd_ds.status_code == 200
    assert upd_ds.json()["name"] == "Core Eval v2"
    assert upd_ds.json()["case_count"] == 1

    upd_case = client.patch(
        f"/api/v1/evaluations/datasets/{ds_id}/cases/{case_id}",
        headers=headers_a,
        json={"tags": ["updated"]},
    )
    assert upd_case.status_code == 200
    assert upd_case.json()["tags"] == ["updated"]

    # List & detail
    listing = client.get("/api/v1/evaluations/datasets", headers=headers_a)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert len(client.get("/api/v1/evaluations/datasets", headers=headers_b).json()["items"]) == 0

    detail = client.get(f"/api/v1/evaluations/datasets/{ds_id}", headers=headers_a)
    assert detail.status_code == 200
    assert detail.json()["total_cases"] == 1

    # Delete case then dataset
    assert (
        client.delete(
            f"/api/v1/evaluations/datasets/{ds_id}/cases/{case_id}", headers=headers_a
        ).status_code
        == 204
    )
    assert (
        client.delete(f"/api/v1/evaluations/datasets/{ds_id}", headers=headers_a).status_code == 204
    )
    assert client.get(f"/api/v1/evaluations/datasets/{ds_id}", headers=headers_a).status_code == 404


def test_dataset_json_and_jsonl_import_export_roundtrip(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers, kb_id, uid = _register_and_kb(client, "import@example.com", "Importer")
    doc_id, chunk_id = _seed_doc_and_chunk(sqlite_engine, owner_id=uid, kb_id=kb_id)

    ds_id = client.post(
        "/api/v1/evaluations/datasets",
        headers=headers,
        json={"name": "Import Set", "knowledge_base_id": kb_id},
    ).json()["id"]

    # Import valid JSON
    json_payload = json.dumps(
        [
            {
                "question": "Q1 from JSON?",
                "expected_answer": "A1",
                "expected_document_ids": [doc_id],
                "expected_chunk_ids": [chunk_id],
                "tags": ["json"],
            }
        ]
    )
    imp_json = client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/import",
        headers=headers,
        json={"format": "json", "content": json_payload},
    )
    assert imp_json.status_code == 201, imp_json.text
    assert imp_json.json()["imported_count"] == 1

    # Import valid JSONL
    jsonl_payload = "\n".join(
        [
            json.dumps({"question": "Q2 from JSONL?", "tags": ["jsonl"]}),
            json.dumps({"question": "Q3 from JSONL?", "expected_source_references": ["rag.pdf"]}),
        ]
    )
    imp_jsonl = client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/import",
        headers=headers,
        json={"format": "jsonl", "content": jsonl_payload},
    )
    assert imp_jsonl.status_code == 201, imp_jsonl.text
    assert imp_jsonl.json()["imported_count"] == 2
    assert imp_jsonl.json()["total_cases"] == 3

    # Export JSON and JSONL
    exp_json = client.get(
        f"/api/v1/evaluations/datasets/{ds_id}/export?format=json", headers=headers
    )
    assert exp_json.status_code == 200
    assert len(exp_json.json()["cases"]) == 3

    exp_jsonl = client.get(
        f"/api/v1/evaluations/datasets/{ds_id}/export?format=jsonl", headers=headers
    )
    assert exp_jsonl.status_code == 200
    assert len([ln for ln in exp_jsonl.text.splitlines() if ln.strip()]) == 3

    # Reject malformed JSON import atomically (count unchanged)
    bad_imp = client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/import",
        headers=headers,
        json={"format": "json", "content": '[{"question": ""}]'},
    )
    assert bad_imp.status_code == 422
    assert (
        client.get(f"/api/v1/evaluations/datasets/{ds_id}/cases", headers=headers).json()["total"]
        == 3
    )
