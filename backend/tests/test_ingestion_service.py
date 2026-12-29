"""Unit tests for transactional, idempotent, retry-safe IngestionService behavior."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.core.config import Settings
from app.db.session import build_session_factory
from app.ingestion.storage import LocalFileStorage
from app.models.document import ChunkEmbedding, Document, DocumentChunk
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.providers.embedding import EmbeddingProvider
from app.providers.factory import DeterministicMockEmbeddingProvider
from app.repositories.document_repo import DocumentRepository
from app.services.ingestion_service import IngestionService
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session


class _FailingEmbeddingProvider(EmbeddingProvider):
    @property
    def model_name(self) -> str:
        return "failing-mock"

    @property
    def dimensions(self) -> int:
        return 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        raise RuntimeError("Simulated embedding backend outage")

    def embed_query(self, text: str) -> list[float]:
        _ = text
        raise RuntimeError("Simulated embedding backend outage")


class _BadDimEmbeddingProvider(EmbeddingProvider):
    @property
    def model_name(self) -> str:
        return "bad-dim-mock"

    @property
    def dimensions(self) -> int:
        return 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * 128 for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        _ = text
        return [0.1] * 128


def _seed_pending_doc(
    sqlite_engine: Engine,
    storage: LocalFileStorage,
    *,
    filename: str = "sample.txt",
    content: bytes = b"Paragraph one.\n\nParagraph two with useful details.",
    status: str = "pending",
    updated_at: datetime | None = None,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    with Session(sqlite_engine) as session:
        user = User(
            email=f"{uuid.uuid4().hex[:8]}@example.com",
            full_name="Ingest Tester",
            password_hash="$argon2id$dummy",
        )
        session.add(user)
        session.flush()
        kb = KnowledgeBase(owner_id=user.id, name="Test KB")
        session.add(kb)
        session.flush()

        temp = storage.temp_dir / f"seed_{uuid.uuid4().hex}.tmp"
        temp.parent.mkdir(parents=True, exist_ok=True)
        temp.write_bytes(content)
        stored = storage.save_from_temp(
            temp,
            owner_id=user.id,
            kb_id=kb.id,
            source_type="txt",
            content_hash=uuid.uuid4().hex * 2,
            size_bytes=len(content),
        )

        doc = Document(
            owner_id=user.id,
            knowledge_base_id=kb.id,
            title=Path(filename).stem,
            original_filename=filename,
            stored_filename=stored.stored_filename,
            source_type="txt",
            content_hash=stored.content_hash,
            mime_type="text/plain",
            file_size_bytes=len(content),
            status=status,
        )
        if updated_at is not None:
            doc.updated_at = updated_at
        session.add(doc)
        session.commit()
        return user.id, kb.id, doc.id


def test_embedding_failure_and_bad_dim_leave_no_partial_chunks(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    storage = LocalFileStorage(test_settings.upload_dir)
    factory = build_session_factory(sqlite_engine)
    _, _, doc_id = _seed_pending_doc(sqlite_engine, storage)

    failing_svc = IngestionService(
        session_factory=factory,
        storage=storage,
        embedding_provider=_FailingEmbeddingProvider(),
        settings=test_settings,
    )
    outcome = failing_svc.process_document(doc_id)
    assert outcome.status == "failed"
    assert outcome.error_message is not None
    # Never expose internal filesystem path in error message
    assert str(storage.base_dir) not in outcome.error_message

    with Session(sqlite_engine) as session:
        doc = session.get(Document, doc_id)
        assert doc is not None and doc.status == "failed"
        assert session.execute(select(DocumentChunk)).all() == []
        assert session.execute(select(ChunkEmbedding)).all() == []

    # Bad embedding dimension must also fail safely without persisting chunks.
    bad_dim_svc = IngestionService(
        session_factory=factory,
        storage=storage,
        embedding_provider=_BadDimEmbeddingProvider(),
        settings=test_settings,
    )
    retry_outcome = bad_dim_svc.process_document(doc_id, allow_retry_failed=True)
    assert retry_outcome.status == "failed"
    assert "validation failed" in (retry_outcome.error_message or "").lower()


def test_retry_is_idempotent_and_prevents_duplicate_chunks_and_embeddings(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    storage = LocalFileStorage(test_settings.upload_dir)
    factory = build_session_factory(sqlite_engine)
    _, _, doc_id = _seed_pending_doc(sqlite_engine, storage, status="failed")

    # Simulate partial leftover chunk/embedding from an earlier crashed run.
    with Session(sqlite_engine) as session:
        stale_chunk = DocumentChunk(
            document_id=doc_id,
            chunk_index=0,
            content="stale leftover chunk",
            token_count=3,
        )
        session.add(stale_chunk)
        session.flush()
        session.add(
            ChunkEmbedding(
                chunk_id=stale_chunk.id,
                model_name="old-model",
                dimensions=384,
                embedding=[0.0] * 384,
            )
        )
        session.commit()

    svc = IngestionService(
        session_factory=factory,
        storage=storage,
        embedding_provider=DeterministicMockEmbeddingProvider(),
        settings=test_settings,
    )
    outcome = svc.process_document(doc_id, allow_retry_failed=True)
    assert outcome.status == "indexed"
    assert outcome.chunk_count == 1

    # Re-running on an already indexed document must skip idempotently.
    second = svc.process_document(doc_id, allow_retry_failed=True)
    assert second.status == "skipped"

    with Session(sqlite_engine) as session:
        chunks = list(
            session.execute(
                select(DocumentChunk).where(DocumentChunk.document_id == doc_id)
            ).scalars()
        )
        embeddings = list(session.execute(select(ChunkEmbedding)).scalars())
        assert len(chunks) == 1
        assert chunks[0].content != "stale leftover chunk"
        assert len(embeddings) == 1
        assert embeddings[0].chunk_id == chunks[0].id


def test_stale_processing_recovery_and_reclaim(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    storage = LocalFileStorage(test_settings.upload_dir)
    factory = build_session_factory(sqlite_engine)
    stale_time = datetime.now(UTC) - timedelta(hours=2)
    _, _, doc_id = _seed_pending_doc(
        sqlite_engine, storage, status="processing", updated_at=stale_time
    )

    svc = IngestionService(
        session_factory=factory,
        storage=storage,
        embedding_provider=DeterministicMockEmbeddingProvider(),
        settings=test_settings,
    )
    recovered = svc.recover_stale_documents()
    assert recovered == 1

    with Session(sqlite_engine) as session:
        doc = session.get(Document, doc_id)
        assert doc is not None and doc.status == "failed"
        assert "restart" in (doc.error_message or "").lower()

    # After recovery, reclaiming for retry succeeds and indexes cleanly.
    outcome = svc.process_document(doc_id, allow_retry_failed=True)
    assert outcome.status == "indexed"


def test_empty_text_document_fails_gracefully(
    test_settings: Settings, sqlite_engine: Engine
) -> None:
    storage = LocalFileStorage(test_settings.upload_dir)
    factory = build_session_factory(sqlite_engine)
    _, _, doc_id = _seed_pending_doc(sqlite_engine, storage, content=b"   \n\n\t  ")

    svc = IngestionService(
        session_factory=factory,
        storage=storage,
        embedding_provider=DeterministicMockEmbeddingProvider(),
        settings=test_settings,
    )
    outcome = svc.process_document(doc_id)
    assert outcome.status == "failed"
    assert "no extractable text" in (outcome.error_message or "").lower()


def test_persistence_error_rolls_back_and_marks_failed(
    test_settings: Settings, sqlite_engine: Engine, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    storage = LocalFileStorage(test_settings.upload_dir)
    factory = build_session_factory(sqlite_engine)
    _, _, doc_id = _seed_pending_doc(sqlite_engine, storage)

    def _boom(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(DocumentRepository, "replace_chunks_and_mark_indexed", _boom)

    svc = IngestionService(
        session_factory=factory,
        storage=storage,
        embedding_provider=DeterministicMockEmbeddingProvider(),
        settings=test_settings,
    )
    outcome = svc.process_document(doc_id)
    assert outcome.status == "failed"
    assert outcome.error_message == "Failed to save processed document chunks and embeddings."

    with Session(sqlite_engine) as session:
        doc = session.get(Document, doc_id)
        assert doc is not None and doc.status == "failed"
        assert session.execute(select(DocumentChunk)).all() == []
