"""Unit and PostgreSQL-SQL compilation tests for Milestone 3.1 dense vector retrieval."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

import pytest
from app.core.config import Settings
from app.providers.embedding import EmbeddingProvider
from app.providers.sentence_transformers_provider import (
    BGE_QUERY_PREFIX,
    SentenceTransformerEmbeddingProvider,
)
from app.retrieval.dense import DenseVectorRetriever
from app.retrieval.errors import InvalidQueryError, QueryEmbeddingError, RetrievalTimeoutError
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository, build_dense_search_statement
from app.schemas.retrieval import RetrievalChunkResult
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError


class _StubEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        *,
        vector: list[float] | None = None,
        dim: int = 384,
        model_name: str = "BAAI/bge-small-en-v1.5",
        error: Exception | None = None,
    ) -> None:
        self._vector = vector if vector is not None else [0.05] * dim
        self._dim = dim
        self._model_name = model_name
        self._error = error
        self.calls: list[str] = []

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dim

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [list(self._vector) for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        self.calls.append(text)
        if self._error is not None:
            raise self._error
        return list(self._vector)


@dataclass
class _FakeCall:
    query_vector: list[float]
    user_id: uuid.UUID
    kb_id: uuid.UUID | None
    top_k: int
    similarity_threshold: float
    embedding_dim: int
    embedding_model: str | None
    timeout_ms: int


class _FakeRetrievalRepo:
    def __init__(self, results: list[RetrievalChunkResult] | None = None) -> None:
        self.results = results or []
        self.calls: list[_FakeCall] = []

    def search_dense(
        self,
        *,
        query_vector: list[float],
        user_id: uuid.UUID,
        kb_id: uuid.UUID | None,
        top_k: int,
        similarity_threshold: float,
        embedding_dim: int,
        embedding_model: str | None = None,
        document_ids: list[uuid.UUID] | None = None,
        timeout_ms: int = 5000,
    ) -> list[RetrievalChunkResult]:
        _ = document_ids
        self.calls.append(
            _FakeCall(
                query_vector=query_vector,
                user_id=user_id,
                kb_id=kb_id,
                top_k=top_k,
                similarity_threshold=similarity_threshold,
                embedding_dim=embedding_dim,
                embedding_model=embedding_model,
                timeout_ms=timeout_ms,
            )
        )
        return self.results[:top_k]


def _make_result(idx: int, score: float, kb_id: uuid.UUID) -> RetrievalChunkResult:
    return RetrievalChunkResult(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        knowledge_base_id=kb_id,
        chunk_index=idx,
        content=f"Relevant passage {idx}",
        score=score,
        distance=round(1.0 - score, 6),
        source_filename="guide.pdf",
        page_number=idx + 1,
        section_heading="Architecture",
        token_count=12,
        retrieval_method="dense",
        metadata={"source_filename": "guide.pdf"},
    )


def test_query_embedding_validation_and_bge_prefix_reuse() -> None:
    class _FakeModel:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def encode(self, texts: list[str], **_kwargs):  # type: ignore[no-untyped-def]
            self.seen.extend(texts)
            return [[0.02] * 384 for _ in texts]

    fake_model = _FakeModel()
    provider = SentenceTransformerEmbeddingProvider(model_instance=fake_model)
    svc = QueryEmbeddingService(provider, expected_dim=384, max_query_chars=100)

    embedded = svc.embed_query("  What\x00 is   pgvector?  ")
    assert embedded.query == "What is pgvector?"
    assert len(embedded.vector) == 384
    assert fake_model.seen == [f"{BGE_QUERY_PREFIX}What is pgvector?"]

    with pytest.raises(InvalidQueryError, match="empty"):
        svc.embed_query("   \n\t  ")
    with pytest.raises(InvalidQueryError, match="maximum length"):
        svc.embed_query("a" * 101)


def test_query_embedding_rejects_bad_dims_nan_and_provider_errors() -> None:
    bad_dim_svc = QueryEmbeddingService(_StubEmbeddingProvider(vector=[0.1] * 383))
    with pytest.raises(QueryEmbeddingError, match="validation"):
        bad_dim_svc.embed_query("valid query")

    nan_svc = QueryEmbeddingService(_StubEmbeddingProvider(vector=[math.nan] + [0.0] * 383))
    with pytest.raises(QueryEmbeddingError, match="validation"):
        nan_svc.embed_query("valid query")

    mismatch_provider = QueryEmbeddingService(
        _StubEmbeddingProvider(dim=768, vector=[0.1] * 768), expected_dim=384
    )
    with pytest.raises(QueryEmbeddingError, match="do not match"):
        mismatch_provider.embed_query("valid query")

    failing_svc = QueryEmbeddingService(
        _StubEmbeddingProvider(error=RuntimeError("model crashed"))
    )
    with pytest.raises(QueryEmbeddingError, match="Failed to generate"):
        failing_svc.embed_query("valid query")


def test_pgvector_sql_compilation_enforces_permissions_filters_and_column_safety() -> None:
    user_id = uuid.uuid4()
    kb_id = uuid.uuid4()
    stmt = build_dense_search_statement(
        query_vector=[0.01] * 384,
        user_id=user_id,
        kb_id=kb_id,
        top_k=5,
        similarity_threshold=0.35,
        embedding_dim=384,
        embedding_model="BAAI/bge-small-en-v1.5",
    )
    compiled = stmt.compile(dialect=postgresql.dialect())
    sql = str(compiled)

    # Uses pgvector cosine distance operator (<=>), status filter, KB filter & permissions.
    assert "<=>" in sql
    assert "documents.owner_id =" in sql
    assert "EXISTS (SELECT 1" in sql
    assert "FROM document_permissions" in sql
    assert "documents.knowledge_base_id =" in sql
    assert "documents.status =" in sql
    assert "chunk_embeddings.dimensions =" in sql
    assert "chunk_embeddings.model_name =" in sql
    assert "ORDER BY distance ASC, document_chunks.id ASC" in sql
    assert "LIMIT" in sql

    # Threshold converted to max_distance (1 - 0.35 = 0.65)
    assert any(
        isinstance(v, float) and math.isclose(v, 0.65, rel_tol=1e-6)
        for v in compiled.params.values()
    )

    # Never select internal paths, raw_text, or raw embedding vector blobs.
    # (chunk_embeddings.embedding appears only inside the `<=>` distance scalar expression.)
    select_clause = sql.split("FROM")[0]
    assert "stored_filename" not in select_clause
    assert "raw_text" not in select_clause
    assert "chunk_embeddings.embedding," not in select_clause
    assert "chunk_embeddings.embedding <=> " in select_clause
    assert "AS distance" in select_clause


def test_dense_retriever_respects_topk_threshold_isolation_and_empty_results() -> None:
    settings = Settings(
        environment="testing",
        jwt_secret_key="t" * 40,
        database_url="sqlite:///:memory:",
        retrieval_default_top_k=3,
        retrieval_max_top_k=10,
        retrieval_similarity_threshold=0.2,
    )
    user_id = uuid.uuid4()
    kb_id = uuid.uuid4()
    rows = [_make_result(i, 0.9 - i * 0.1, kb_id) for i in range(4)]

    provider = _StubEmbeddingProvider()
    q_svc = QueryEmbeddingService(provider)
    repo = _FakeRetrievalRepo(results=rows)
    retriever = DenseVectorRetriever(
        query_embedding_service=q_svc,
        retrieval_repo=repo,  # type: ignore[arg-type]
        settings=settings,
    )

    resp = retriever.retrieve(
        query="semantic search",
        user_id=user_id,
        kb_id=kb_id,
        top_k=2,
        similarity_threshold=0.5,
    )
    assert resp.strategy == "dense"
    assert resp.result_count == 2
    assert resp.results[0].score >= resp.results[1].score
    assert resp.results[0].page_number == 1
    assert resp.results[0].section_heading == "Architecture"
    assert resp.latency_ms >= 0
    assert repo.calls[0].user_id == user_id
    assert repo.calls[0].kb_id == kb_id
    assert repo.calls[0].similarity_threshold == 0.5
    assert repo.calls[0].embedding_model == "BAAI/bge-small-en-v1.5"

    # Reusing embedded_query avoids re-calling the provider.
    precomputed = q_svc.embed_query("cached query")
    calls_before = len(provider.calls)
    retriever.retrieve(query="ignored", user_id=user_id, embedded_query=precomputed)
    assert len(provider.calls) == calls_before

    # Validation bounds
    with pytest.raises(InvalidQueryError, match="between 1 and 10"):
        retriever.retrieve(query="ok", user_id=user_id, top_k=11)
    with pytest.raises(InvalidQueryError, match="between -1.0 and 1.0"):
        retriever.retrieve(query="ok", user_id=user_id, similarity_threshold=1.5)

    # Provider failure prevents DB query
    failing_retriever = DenseVectorRetriever(
        query_embedding_service=QueryEmbeddingService(
            _StubEmbeddingProvider(error=RuntimeError("down"))
        ),
        retrieval_repo=repo,  # type: ignore[arg-type]
        settings=settings,
    )
    repo_calls_before = len(repo.calls)
    with pytest.raises(QueryEmbeddingError):
        failing_retriever.retrieve(query="hello", user_id=user_id)
    assert len(repo.calls) == repo_calls_before

    # Empty results
    empty_retriever = DenseVectorRetriever(
        query_embedding_service=q_svc,
        retrieval_repo=_FakeRetrievalRepo(results=[]),  # type: ignore[arg-type]
        settings=settings,
    )
    empty_resp = empty_retriever.retrieve(query="no match", user_id=user_id)
    assert empty_resp.result_count == 0
    assert empty_resp.results == []


def test_repository_maps_postgres_statement_timeout() -> None:
    class _TimeoutSession:
        def get_bind(self):  # type: ignore[no-untyped-def]
            return None

        def execute(self, _stmt):  # type: ignore[no-untyped-def]
            raise OperationalError(
                "SELECT 1", {}, Exception("canceling statement due to statement timeout")
            )

    repo = RetrievalRepository(_TimeoutSession())  # type: ignore[arg-type]
    with pytest.raises(RetrievalTimeoutError, match="timed out"):
        repo.search_dense(
            query_vector=[0.1] * 384,
            user_id=uuid.uuid4(),
            kb_id=None,
            top_k=5,
            similarity_threshold=0.0,
            embedding_dim=384,
        )
