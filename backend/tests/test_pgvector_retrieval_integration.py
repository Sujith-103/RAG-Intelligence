"""Live PostgreSQL 16 + pgvector dense retrieval integration tests.

Skipped automatically unless RUN_INTEGRATION_TESTS=1 is set in the environment.
"""

from __future__ import annotations

import os
import uuid

import pytest
from app.core.config import Settings
from app.db.session import build_engine, build_session_factory
from app.models.document import ChunkEmbedding, Document, DocumentChunk, DocumentPermission
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.retrieval.repository import RetrievalRepository

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Requires live PostgreSQL + pgvector (set RUN_INTEGRATION_TESTS=1).",
    ),
]


def test_pgvector_dense_search_permissions_and_ranking() -> None:
    settings = Settings()
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    model_name = f"test-model-{uuid.uuid4().hex[:8]}"

    def _unit(dim_idx: int) -> list[float]:
        vec = [0.0] * 384
        vec[dim_idx] = 1.0
        return vec

    created_user_ids: list[uuid.UUID] = []
    try:
        with factory() as session:
            alice = User(
                email=f"alice-{uuid.uuid4().hex[:6]}@example.com",
                full_name="Alice",
                password_hash="$argon2id$test",
            )
            bob = User(
                email=f"bob-{uuid.uuid4().hex[:6]}@example.com",
                full_name="Bob",
                password_hash="$argon2id$test",
            )
            session.add_all([alice, bob])
            session.flush()
            created_user_ids.extend([alice.id, bob.id])

            kb_alice = KnowledgeBase(owner_id=alice.id, name="Alice KB")
            session.add(kb_alice)
            session.flush()

            doc_shared = Document(
                owner_id=alice.id,
                knowledge_base_id=kb_alice.id,
                title="Shared Doc",
                original_filename="shared.txt",
                source_type="txt",
                content_hash=uuid.uuid4().hex * 2,
                status="indexed",
            )
            doc_private = Document(
                owner_id=alice.id,
                knowledge_base_id=kb_alice.id,
                title="Private Doc",
                original_filename="private.txt",
                source_type="txt",
                content_hash=uuid.uuid4().hex * 2,
                status="indexed",
            )
            session.add_all([doc_shared, doc_private])
            session.flush()

            # Share only doc_shared with Bob.
            session.add(
                DocumentPermission(
                    document_id=doc_shared.id,
                    user_id=bob.id,
                    role="viewer",
                    granted_by=alice.id,
                )
            )
            c_shared = DocumentChunk(
                document_id=doc_shared.id, chunk_index=0, content="Shared vector"
            )
            c_private = DocumentChunk(
                document_id=doc_private.id, chunk_index=0, content="Private vector"
            )
            session.add_all([c_shared, c_private])
            session.flush()

            session.add_all(
                [
                    ChunkEmbedding(
                        chunk_id=c_shared.id,
                        model_name=model_name,
                        dimensions=384,
                        embedding=_unit(0),
                    ),
                    ChunkEmbedding(
                        chunk_id=c_private.id,
                        model_name=model_name,
                        dimensions=384,
                        embedding=_unit(0),
                    ),
                ]
            )
            session.commit()

            repo = RetrievalRepository(session)
            bob_results = repo.search_dense(
                query_vector=_unit(0),
                user_id=bob.id,
                kb_id=kb_alice.id,
                top_k=5,
                similarity_threshold=0.9,
                embedding_dim=384,
                embedding_model=model_name,
            )
            assert len(bob_results) == 1
            assert bob_results[0].document_id == doc_shared.id
            assert bob_results[0].score == pytest.approx(1.0, abs=1e-4)
    finally:
        if created_user_ids:
            with factory() as cleanup:
                for uid in created_user_ids:
                    user = cleanup.get(User, uid)
                    if user is not None:
                        cleanup.delete(user)
                cleanup.commit()
        engine.dispose()
