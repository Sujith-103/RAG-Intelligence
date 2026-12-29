"""Unit and PostgreSQL SQL compilation tests for Milestone 3.2 keyword and hybrid retrieval."""

from __future__ import annotations

import math
import uuid

import pytest
from app.core.config import Settings
from app.retrieval.dense import DenseVectorRetriever
from app.retrieval.errors import InvalidQueryError
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.keyword import KeywordRetriever
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import build_keyword_search_statement
from app.retrieval.rrf import reciprocal_rank_fusion
from app.schemas.retrieval import RetrievalChunkResult
from sqlalchemy.dialects import postgresql
from tests.test_dense_retrieval import _StubEmbeddingProvider


def _chunk(
    chunk_id: uuid.UUID,
    *,
    score: float,
    method: str = "dense",
    page: int | None = 1,
    heading: str | None = "Section A",
) -> RetrievalChunkResult:
    return RetrievalChunkResult(
        chunk_id=chunk_id,
        document_id=uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        chunk_index=0,
        content=f"Passage for {chunk_id}",
        score=score,
        distance=round(1.0 - score, 6) if method == "dense" else None,
        source_filename="doc.pdf",
        page_number=page,
        section_heading=heading,
        token_count=10,
        retrieval_method=method,  # type: ignore[arg-type]
        metadata={"source_filename": "doc.pdf"},
    )


class _DualFakeRepo:
    def __init__(
        self,
        dense_results: list[RetrievalChunkResult],
        keyword_results: list[RetrievalChunkResult],
    ) -> None:
        self.dense_results = dense_results
        self.keyword_results = keyword_results
        self.dense_calls: list[tuple[uuid.UUID, uuid.UUID | None, int]] = []
        self.keyword_calls: list[tuple[uuid.UUID, uuid.UUID | None, int]] = []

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
        _ = (
            query_vector,
            similarity_threshold,
            embedding_dim,
            embedding_model,
            document_ids,
            timeout_ms,
        )
        self.dense_calls.append((user_id, kb_id, top_k))
        return self.dense_results[:top_k]

    def search_keyword(
        self,
        *,
        query: str,
        user_id: uuid.UUID,
        kb_id: uuid.UUID | None,
        top_k: int,
        document_ids: list[uuid.UUID] | None = None,
        timeout_ms: int = 5000,
    ) -> list[RetrievalChunkResult]:
        _ = (query, document_ids, timeout_ms)
        self.keyword_calls.append((user_id, kb_id, top_k))
        return self.keyword_results[:top_k]


def test_keyword_fts_sql_compilation_uses_tsvector_and_permissions() -> None:
    stmt = build_keyword_search_statement(
        query="hybrid search fusion",
        user_id=uuid.uuid4(),
        kb_id=uuid.uuid4(),
        top_k=5,
    )
    compiled = stmt.compile(dialect=postgresql.dialect())
    sql = str(compiled)

    assert "websearch_to_tsquery" in sql
    assert "ts_rank_cd" in sql
    assert "document_chunks.search_tsv @@" in sql
    assert "documents.owner_id =" in sql
    assert "EXISTS (SELECT 1" in sql
    assert "FROM document_permissions" in sql
    assert "documents.status =" in sql
    assert "documents.knowledge_base_id =" in sql
    assert "ORDER BY rank DESC, document_chunks.id ASC" in sql
    assert "LIMIT" in sql

    select_clause = sql.split("FROM")[0]
    assert "stored_filename" not in select_clause
    assert "raw_text" not in select_clause


def test_rrf_formula_merging_dedup_and_deterministic_tie_breaking() -> None:
    c_both = uuid.UUID("00000000-0000-0000-0000-000000000001")
    c_dense_only = uuid.UUID("00000000-0000-0000-0000-000000000002")
    c_kw_only = uuid.UUID("00000000-0000-0000-0000-000000000003")

    k = 60
    fused = reciprocal_rank_fusion(
        {
            # Duplicate c_both in same list must count only once at rank 1.
            "dense": [
                _chunk(c_both, score=0.9, method="dense"),
                _chunk(c_both, score=0.85, method="dense"),
                _chunk(c_dense_only, score=0.8, method="dense"),
            ],
            "keyword": [
                _chunk(c_kw_only, score=0.5, method="keyword"),
                _chunk(c_both, score=0.4, method="keyword"),
            ],
        },
        rrf_k=k,
        top_k=5,
    )

    assert len(fused) == 3
    assert fused[0].chunk_id == c_both
    expected_both = round(1.0 / (k + 1) + 1.0 / (k + 2), 6)
    assert math.isclose(fused[0].score, expected_both, abs_tol=1e-6)
    assert fused[0].retrieval_method == "hybrid"
    assert fused[0].distance is None
    assert fused[0].metadata["strategy_ranks"] == {"dense": 1, "keyword": 2}
    assert fused[0].metadata["rrf_sources"] == ["dense", "keyword"]

    # c_kw_only (rank 1 in keyword) outranks c_dense_only (rank 2 in dense).
    assert fused[1].chunk_id == c_kw_only
    assert fused[2].chunk_id == c_dense_only

    # Custom rrf_k changes score magnitude cleanly.
    fused_k10 = reciprocal_rank_fusion(
        {"dense": [_chunk(c_dense_only, score=0.9, method="dense")]},
        rrf_k=10,
        top_k=1,
    )
    assert math.isclose(fused_k10[0].score, round(1.0 / 11, 6), abs_tol=1e-6)

    # Exact tie breaks deterministically by str(chunk_id).
    id_a = uuid.UUID("00000000-0000-0000-0000-0000000000aa")
    id_b = uuid.UUID("00000000-0000-0000-0000-0000000000bb")
    tied = reciprocal_rank_fusion(
        {
            "dense": [_chunk(id_b, score=0.9, method="dense")],
            "keyword": [_chunk(id_a, score=0.9, method="keyword")],
        },
        rrf_k=60,
        top_k=2,
    )
    assert [r.chunk_id for r in tied] == [id_a, id_b]

    with pytest.raises(ValueError, match="rrf_k"):
        reciprocal_rank_fusion({}, rrf_k=0, top_k=5)
    with pytest.raises(ValueError, match="top_k"):
        reciprocal_rank_fusion({}, rrf_k=60, top_k=0)


def test_hybrid_retriever_handles_one_empty_side_and_candidate_pool_size() -> None:
    settings = Settings(
        environment="testing",
        jwt_secret_key="t" * 40,
        retrieval_default_top_k=3,
        retrieval_max_top_k=10,
        retrieval_dense_candidate_k=30,
        retrieval_keyword_candidate_k=25,
        retrieval_rrf_k=60,
    )
    user_id = uuid.uuid4()
    kb_id = uuid.uuid4()
    c1 = uuid.uuid4()

    q_svc = QueryEmbeddingService(_StubEmbeddingProvider())
    # Missing keyword results -> still returns dense ranked results via RRF.
    repo = _DualFakeRepo(dense_results=[_chunk(c1, score=0.88, method="dense")], keyword_results=[])
    hybrid = HybridRetriever(
        dense_retriever=DenseVectorRetriever(
            query_embedding_service=q_svc,
            retrieval_repo=repo,  # type: ignore[arg-type]
            settings=settings,
        ),
        keyword_retriever=KeywordRetriever(
            retrieval_repo=repo,  # type: ignore[arg-type]
            query_validator=q_svc,
            settings=settings,
        ),
        settings=settings,
    )

    resp = hybrid.retrieve(query="vector ranking", user_id=user_id, kb_id=kb_id, top_k=5)
    assert resp.strategy == "hybrid"
    assert resp.result_count == 1
    assert resp.results[0].chunk_id == c1
    assert resp.metadata["dense_candidates"] == 1
    assert resp.metadata["keyword_candidates"] == 0
    # Candidate pool respects configured values even when larger than retrieval_max_top_k.
    assert repo.dense_calls == [(user_id, kb_id, 30)]
    assert repo.keyword_calls == [(user_id, kb_id, 25)]

    # Missing dense results -> still returns keyword results via RRF.
    repo_kw_only = _DualFakeRepo(
        dense_results=[],
        keyword_results=[_chunk(c1, score=0.42, method="keyword")],
    )
    hybrid_kw = HybridRetriever(
        dense_retriever=DenseVectorRetriever(
            query_embedding_service=q_svc,
            retrieval_repo=repo_kw_only,  # type: ignore[arg-type]
            settings=settings,
        ),
        keyword_retriever=KeywordRetriever(
            retrieval_repo=repo_kw_only,  # type: ignore[arg-type]
            query_validator=q_svc,
            settings=settings,
        ),
        settings=settings,
    )
    resp_kw = hybrid_kw.retrieve(query="exact term", user_id=user_id, kb_id=kb_id, top_k=5)
    assert resp_kw.result_count == 1
    assert resp_kw.metadata["dense_candidates"] == 0
    assert resp_kw.metadata["keyword_candidates"] == 1

    # Invalid top_k rejected cleanly.
    with pytest.raises(InvalidQueryError, match="between 1 and 10"):
        hybrid.retrieve(query="valid", user_id=user_id, kb_id=kb_id, top_k=11)
