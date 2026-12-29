"""Schema metadata and Alembic migration sanity checks (no live Postgres required)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import app.models  # noqa: F401
import pytest
from app.db.base import Base
from app.models.document import ChunkEmbedding, Document, DocumentChunk, DocumentPermission
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from sqlalchemy import Engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

EXPECTED_TABLES = {
    "users",
    "knowledge_bases",
    "documents",
    "document_permissions",
    "document_chunks",
    "chunk_embeddings",
    "conversations",
    "messages",
    "citations",
    "evaluation_datasets",
    "evaluation_dataset_items",
    "evaluation_runs",
    "evaluation_results",
}


def test_all_expected_tables_registered_on_metadata() -> None:
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables.keys()))


def test_migration_files_load_cleanly() -> None:
    versions_dir = Path(__file__).resolve().parent.parent / "alembic" / "versions"
    expected_migrations = [
        ("0001_initial_schema.py", "0001_initial_schema", None),
        ("0002_knowledge_bases_and_ingestion.py", "0002_kb_and_ingestion", "0001_initial_schema"),
        ("0003_conversations_kb_and_archive.py", "0003_conv_kb_archive", "0002_kb_and_ingestion"),
    ]
    for filename, revision, down_revision in expected_migrations:
        path = versions_dir / filename
        assert path.exists(), f"Missing migration: {filename}"
        spec = importlib.util.spec_from_file_location(revision, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.revision == revision
        assert module.down_revision == down_revision
        assert callable(module.upgrade)
        assert callable(module.downgrade)


def test_sqlite_schema_creation_succeeds(sqlite_engine: Engine) -> None:
    tables = set(inspect(sqlite_engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables)


def test_document_duplicate_hash_scoped_to_knowledge_base(sqlite_engine: Engine) -> None:
    with Session(sqlite_engine) as session:
        user = User(
            email="dedup@example.com",
            full_name="Dedup Tester",
            password_hash="$argon2id$dummy",
        )
        session.add(user)
        session.flush()

        kb_a = KnowledgeBase(owner_id=user.id, name="KB A")
        kb_b = KnowledgeBase(owner_id=user.id, name="KB B")
        session.add_all([kb_a, kb_b])
        session.flush()

        # Same content hash is allowed across different knowledge bases.
        session.add(
            Document(
                owner_id=user.id,
                knowledge_base_id=kb_a.id,
                title="Doc A",
                source_type="pdf",
                content_hash="abc123" * 10 + "abcd",
            )
        )
        session.add(
            Document(
                owner_id=user.id,
                knowledge_base_id=kb_b.id,
                title="Doc B",
                source_type="pdf",
                content_hash="abc123" * 10 + "abcd",
            )
        )
        session.commit()

        # Duplicate content hash inside the same knowledge base must fail.
        session.add(
            Document(
                owner_id=user.id,
                knowledge_base_id=kb_a.id,
                title="Doc A Duplicate",
                source_type="pdf",
                content_hash="abc123" * 10 + "abcd",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_knowledge_base_delete_cascades_children(sqlite_engine: Engine) -> None:
    with Session(sqlite_engine) as session:
        user = User(
            email="cascade@example.com",
            full_name="Cascade Tester",
            password_hash="$argon2id$dummy",
        )
        session.add(user)
        session.flush()

        kb = KnowledgeBase(owner_id=user.id, name="Cascade KB")
        session.add(kb)
        session.flush()

        doc = Document(
            owner_id=user.id,
            knowledge_base_id=kb.id,
            title="Report",
            source_type="txt",
            content_hash="f" * 64,
            stored_filename="stored-report-uuid.txt",
        )
        session.add(doc)
        session.flush()

        perm = DocumentPermission(document_id=doc.id, user_id=user.id, role="owner")
        chunk = DocumentChunk(document_id=doc.id, chunk_index=0, content="hello world")
        session.add_all([perm, chunk])
        session.flush()

        emb = ChunkEmbedding(
            chunk_id=chunk.id,
            model_name="BAAI/bge-small-en-v1.5",
            dimensions=384,
            embedding=[0.0] * 384,
        )
        session.add(emb)
        session.commit()

        session.delete(kb)
        session.commit()

        assert session.execute(select(Document)).all() == []
        assert session.execute(select(DocumentPermission)).all() == []
        assert session.execute(select(DocumentChunk)).all() == []
        assert session.execute(select(ChunkEmbedding)).all() == []
