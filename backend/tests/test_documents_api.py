"""API tests for document upload, listing, pagination, status, chunks, retry, and deletion."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from app.models.document import ChunkEmbedding, Document, DocumentChunk
from app.providers.factory import DeterministicMockEmbeddingProvider
from app.services.ingestion_service import InlineIngestionRunner
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from tests.test_file_validator import _make_minimal_pdf


def _make_inline_client(settings: Settings, engine: Engine) -> TestClient:
    app = create_app(
        settings=settings,
        engine=engine,
        embedding_provider=DeterministicMockEmbeddingProvider(),
    )
    # Swap to synchronous InlineIngestionRunner for deterministic single-thread SQLite tests.
    app.state.ingestion_runner.shutdown(wait=True)
    app.state.ingestion_runner = InlineIngestionRunner(app.state.ingestion_service)
    return TestClient(app)


def _register_and_kb(
    client: TestClient, email: str, name: str, kb_name: str = "My KB"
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


def _make_docx_bytes() -> bytes:
    buf = io.BytesIO()
    doc = DocxDocument()
    doc.add_heading("Design", level=1)
    doc.add_paragraph("Modular RAG pipeline architecture.")
    doc.save(buf)
    return buf.getvalue()


def test_upload_and_ingest_all_supported_formats(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    with _make_inline_client(test_settings, sqlite_engine) as client:
        headers, kb_id = _register_and_kb(client, "uploader@example.com", "Uploader")

        uploads = [
            ("guide.pdf", _make_minimal_pdf(["Page one alpha", "Page two beta"]), "pdf", 2),
            ("design.docx", _make_docx_bytes(), "docx", None),
            ("notes.txt", b"Plain text knowledge entry.", "txt", None),
            ("readme.md", b"# Heading\n\nMarkdown body text.", "md", None),
        ]

        doc_ids: list[str] = []
        for filename, content, expected_type, expected_pages in uploads:
            resp = client.post(
                f"/api/v1/knowledge-bases/{kb_id}/documents",
                headers=headers,
                files={"file": (filename, content, "application/octet-stream")},
            )
            assert resp.status_code == 202, f"{filename}: {resp.text}"
            body = resp.json()
            assert body["job_dispatched"] is True
            doc = body["document"]
            assert doc["source_type"] == expected_type
            assert doc["status"] == "indexed"
            assert doc["page_count"] == expected_pages
            assert doc["chunk_count"] >= 1
            # Never leak internal storage filenames or filesystem paths.
            assert "stored_filename" not in doc
            assert str(test_settings.upload_dir) not in str(doc)
            doc_ids.append(doc["id"])

        # Pagination & filtering
        page1 = client.get(
            f"/api/v1/knowledge-bases/{kb_id}/documents?page=1&page_size=2",
            headers=headers,
        )
        assert page1.status_code == 200
        assert page1.json()["total"] == 4
        assert len(page1.json()["items"]) == 2
        assert page1.json()["has_more"] is True

        filtered = client.get(
            f"/api/v1/knowledge-bases/{kb_id}/documents?source_type=pdf&search=guide",
            headers=headers,
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["items"][0]["source_type"] == "pdf"

        # Status & chunks endpoints for PDF
        pdf_id = doc_ids[0]
        status_resp = client.get(f"/api/v1/documents/{pdf_id}/status", headers=headers)
        assert status_resp.status_code == 200
        assert status_resp.json()["status"] == "indexed"

        chunks_resp = client.get(f"/api/v1/documents/{pdf_id}/chunks", headers=headers)
        assert chunks_resp.status_code == 200
        assert chunks_resp.json()["total"] == 2
        assert chunks_resp.json()["items"][0]["page_number"] == 1
        assert chunks_resp.json()["items"][1]["page_number"] == 2

        # Duplicate upload in same KB rejected with 409
        dup = client.post(
            f"/api/v1/knowledge-bases/{kb_id}/documents",
            headers=headers,
            files={"file": ("notes_copy.txt", b"Plain text knowledge entry.", "text/plain")},
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "document_already_exists"

        # Same file allowed in a second KB
        kb2_id = client.post(
            "/api/v1/knowledge-bases", headers=headers, json={"name": "Second KB"}
        ).json()["id"]
        in_kb2 = client.post(
            f"/api/v1/knowledge-bases/{kb2_id}/documents",
            headers=headers,
            files={"file": ("notes.txt", b"Plain text knowledge entry.", "text/plain")},
        )
        assert in_kb2.status_code == 202


def test_upload_rejects_unsupported_and_oversized_files(
    tmp_path: Path, sqlite_engine: Engine
) -> None:
    small_settings = Settings(
        environment="testing",
        jwt_secret_key="test-secret-key-with-sufficient-length-1234567890",
        database_url="sqlite:///:memory:",
        upload_dir=str(tmp_path / "uploads"),
        max_upload_size_mb=1,
        embedding_provider="mock",
    )
    with _make_inline_client(small_settings, sqlite_engine) as client:
        headers, kb_id = _register_and_kb(client, "sec@example.com", "Sec User")

        spoofed = client.post(
            f"/api/v1/knowledge-bases/{kb_id}/documents",
            headers=headers,
            files={"file": ("fake.pdf", b"not a real pdf", "application/pdf")},
        )
        assert spoofed.status_code == 415
        assert spoofed.json()["error"]["code"] == "unsupported_file_type"

        oversize = client.post(
            f"/api/v1/knowledge-bases/{kb_id}/documents",
            headers=headers,
            files={"file": ("big.txt", b"a" * (1024 * 1024 + 100), "text/plain")},
        )
        assert oversize.status_code == 413
        assert oversize.json()["error"]["code"] == "file_too_large"

        # No leftover files in upload directory or _tmp
        upload_root = Path(small_settings.upload_dir)
        if upload_root.exists():
            leftover = [p for p in upload_root.rglob("*") if p.is_file()]
            assert leftover == []


def test_document_and_kb_authorization_isolation(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    with _make_inline_client(test_settings, sqlite_engine) as client:
        alice_headers, alice_kb = _register_and_kb(client, "alice-d@example.com", "Alice")
        bob_headers, _ = _register_and_kb(client, "bob-d@example.com", "Bob", kb_name="Bob KB")

        upload = client.post(
            f"/api/v1/knowledge-bases/{alice_kb}/documents",
            headers=alice_headers,
            files={"file": ("secret.txt", b"Alice private notes.", "text/plain")},
        )
        assert upload.status_code == 202
        doc_id = upload.json()["document"]["id"]

        # Unauthenticated requests rejected
        assert client.get(f"/api/v1/documents/{doc_id}").status_code == 401
        assert client.get(f"/api/v1/knowledge-bases/{alice_kb}/documents").status_code == 401

        # Bob cannot upload to, list, inspect, retry, or delete Alice's KB/document
        assert (
            client.post(
                f"/api/v1/knowledge-bases/{alice_kb}/documents",
                headers=bob_headers,
                files={"file": ("x.txt", b"nope", "text/plain")},
            ).status_code
            == 404
        )
        assert (
            client.get(f"/api/v1/knowledge-bases/{alice_kb}/documents", headers=bob_headers)
            .status_code
            == 404
        )
        assert client.get(f"/api/v1/documents/{doc_id}", headers=bob_headers).status_code == 404
        assert (
            client.get(f"/api/v1/documents/{doc_id}/status", headers=bob_headers).status_code == 404
        )
        assert (
            client.get(f"/api/v1/documents/{doc_id}/chunks", headers=bob_headers).status_code == 404
        )
        assert (
            client.post(f"/api/v1/documents/{doc_id}/retry", headers=bob_headers).status_code == 404
        )
        assert client.delete(f"/api/v1/documents/{doc_id}", headers=bob_headers).status_code == 404


def test_delete_document_cleans_db_and_disk_file(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    with _make_inline_client(test_settings, sqlite_engine) as client:
        headers, kb_id = _register_and_kb(client, "del@example.com", "Delete User")
        resp = client.post(
            f"/api/v1/knowledge-bases/{kb_id}/documents",
            headers=headers,
            files={"file": ("remove.txt", b"Content to delete.", "text/plain")},
        )
        assert resp.status_code == 202
        doc_id = uuid.UUID(resp.json()["document"]["id"])

        with Session(sqlite_engine) as session:
            doc = session.get(Document, doc_id)
            assert doc is not None and doc.stored_filename is not None
            stored_path = (
                Path(test_settings.upload_dir)
                / str(doc.owner_id)
                / str(doc.knowledge_base_id)
                / doc.stored_filename
            )
            assert stored_path.is_file()

        del_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        assert del_resp.status_code == 204
        assert not stored_path.exists()

        with Session(sqlite_engine) as session:
            assert session.get(Document, doc_id) is None
            assert session.execute(select(DocumentChunk)).all() == []
            assert session.execute(select(ChunkEmbedding)).all() == []


def test_retry_endpoint_rejects_indexed_document(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    with _make_inline_client(test_settings, sqlite_engine) as client:
        headers, kb_id = _register_and_kb(client, "noretry@example.com", "No Retry")
        resp = client.post(
            f"/api/v1/knowledge-bases/{kb_id}/documents",
            headers=headers,
            files={"file": ("done.txt", b"Already indexed.", "text/plain")},
        )
        doc_id = resp.json()["document"]["id"]
        retry = client.post(f"/api/v1/documents/{doc_id}/retry", headers=headers)
        assert retry.status_code == 409
        assert retry.json()["error"]["code"] == "document_not_retryable"
