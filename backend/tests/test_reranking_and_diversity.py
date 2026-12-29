"""Unit tests for Milestone 5.1: rerankers, MMR diversity, and document_ids filtering."""

from __future__ import annotations

import time
import uuid

import pytest
from app.core.config import Settings
from app.retrieval.diversity import apply_mmr_diversity, jaccard_similarity
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import (
    RetrievalRepository,
    build_dense_search_statement,
    build_keyword_search_statement,
)
from app.retrieval.reranker import (
    CrossEncoderReranker,
    LexicalOverlapReranker,
    NoOpReranker,
    Reranker,
    build_reranker,
    rerank_with_fallback,
)
from app.schemas.retrieval import RetrievalChunkResult, SearchRequest
from app.services.retrieval_service import UnifiedRetrievalService
from sqlalchemy.dialects import postgresql


def _chunk(
    content: str,
    *,
    score: float = 0.5,
    chunk_index: int = 0,
    doc_id: uuid.UUID | None = None,
    heading: str | None = None,
) -> RetrievalChunkResult:
    return RetrievalChunkResult(
        chunk_id=uuid.uuid4(),
        document_id=doc_id or uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        chunk_index=chunk_index,
        content=content,
        score=score,
        source_filename="doc.pdf",
        page_number=1,
        section_heading=heading,
        token_count=len(content.split()),
        retrieval_method="hybrid",
    )


class _FailingReranker(Reranker):
    @property
    def provider_name(self) -> str:
        return "failing"

    def score(self, query: str, candidates: list[RetrievalChunkResult]) -> list[float]:
        _ = (query, candidates)
        raise RuntimeError("boom")


class _SlowReranker(Reranker):
    @property
    def provider_name(self) -> str:
        return "slow"

    def score(self, query: str, candidates: list[RetrievalChunkResult]) -> list[float]:
        _ = query
        time.sleep(0.05)
        return [float(c.score) for c in candidates]


class _FakeCrossEncoderModel:
    def __init__(self, scores: list[float]) -> None:
        self._scores = scores
        self.calls: list[list[tuple[str, str]]] = []

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        self.calls.append(pairs)
        return self._scores


class _FakeEmbedProvider:
    model_name = "BAAI/bge-small-en-v1.5"
    dimensions = 384

    def embed_query(self, text: str) -> list[float]:
        _ = text
        return [0.01] * 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.01] * 384 for _ in texts]


class _FakeRepo(RetrievalRepository):
    def __init__(self, rows: list[RetrievalChunkResult]) -> None:
        self._rows = rows
        self.seen_doc_ids: list[list[uuid.UUID] | None] = []

    def user_can_access_knowledge_base(self, kb_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        _ = (kb_id, user_id)
        return True

    def search_dense(self, **kwargs):  # type: ignore[no-untyped-def]
        self.seen_doc_ids.append(kwargs.get("document_ids"))
        doc_filter = kwargs.get("document_ids")
        rows = [r for r in self._rows if not doc_filter or r.document_id in doc_filter]
        return rows[: kwargs["top_k"]]

    def search_keyword(self, **kwargs):  # type: ignore[no-untyped-def]
        self.seen_doc_ids.append(kwargs.get("document_ids"))
        doc_filter = kwargs.get("document_ids")
        rows = [r for r in self._rows if not doc_filter or r.document_id in doc_filter]
        return rows[: kwargs["top_k"]]


def test_noop_reranker_preserves_order_and_scores() -> None:
    c1 = _chunk("alpha", score=0.9)
    c2 = _chunk("beta", score=0.4)
    reranker = NoOpReranker()
    out = reranker.rerank(query="beta", candidates=[c1, c2], top_k=2)
    assert [c.chunk_id for c in out] == [c1.chunk_id, c2.chunk_id]
    assert out[0].score == 0.9
    assert out[0].metadata["reranker"] == "none"


def test_lexical_overlap_reranker_promotes_exact_phrase_match() -> None:
    weak = _chunk("General discussion about fruit baskets.", score=0.85)
    strong = _chunk(
        "Reciprocal rank fusion merges ranked retrieval lists.",
        score=0.55,
        heading="Hybrid Search",
    )
    reranker = LexicalOverlapReranker()
    out = reranker.rerank(query="reciprocal rank fusion", candidates=[weak, strong], top_k=2)
    assert out[0].chunk_id == strong.chunk_id
    assert out[0].metadata["original_rank"] == 2
    assert out[0].metadata["reranked_rank"] == 1
    assert out[0].score > out[1].score


def test_cross_encoder_reranker_uses_injected_model_without_download() -> None:
    c1 = _chunk("first passage")
    c2 = _chunk("second passage")
    fake = _FakeCrossEncoderModel([0.1, 0.95])
    reranker = CrossEncoderReranker(model_instance=fake)
    assert reranker.is_loaded is True
    out = reranker.rerank(query="test query", candidates=[c1, c2], top_k=2)
    assert [c.chunk_id for c in out] == [c2.chunk_id, c1.chunk_id]
    assert len(fake.calls) == 1
    assert fake.calls[0] == [("test query", "first passage"), ("test query", "second passage")]


def test_cross_encoder_reranker_lazy_not_loaded_by_factory() -> None:
    settings = Settings(reranker_provider="cross_encoder", reranker_model="fake/model")
    reranker = build_reranker(settings)
    assert isinstance(reranker, CrossEncoderReranker)
    assert reranker.is_loaded is False


def test_rerank_with_fallback_handles_error_and_timeout() -> None:
    c1 = _chunk("alpha", score=0.8)
    c2 = _chunk("beta", score=0.6)

    out_err, meta_err = rerank_with_fallback(
        reranker=_FailingReranker(),
        query="beta",
        candidates=[c1, c2],
        top_k=2,
    )
    assert [c.chunk_id for c in out_err] == [c1.chunk_id, c2.chunk_id]
    assert meta_err["reranked"] is False
    assert meta_err["fallback_reason"] == "error"

    out_to, meta_to = rerank_with_fallback(
        reranker=_SlowReranker(),
        query="beta",
        candidates=[c1, c2],
        top_k=2,
        timeout_seconds=0.005,
    )
    assert [c.chunk_id for c in out_to] == [c1.chunk_id, c2.chunk_id]
    assert meta_to["reranked"] is False
    assert meta_to["fallback_reason"] == "timeout"


def test_mmr_diversity_deduplicates_near_identical_chunks() -> None:
    first = _chunk("pgvector cosine similarity search with hnsw index", score=0.95)
    near_dup = _chunk("pgvector cosine similarity search with hnsw index tuning", score=0.92)
    diverse = _chunk("postgresql full text search using tsvector gin index", score=0.88)

    assert jaccard_similarity({"a", "b"}, {"b", "c"}) == pytest.approx(1 / 3)
    selected = apply_mmr_diversity([first, near_dup, diverse], top_k=2, lambda_param=0.5)
    assert [c.chunk_id for c in selected] == [first.chunk_id, diverse.chunk_id]

    assert apply_mmr_diversity([], top_k=3) == []
    with pytest.raises(ValueError):
        apply_mmr_diversity([first, diverse], top_k=2, lambda_param=1.5)


def test_document_ids_sql_filter_preserves_permission_predicate() -> None:
    user_id = uuid.uuid4()
    kb_id = uuid.uuid4()
    doc_ids = [uuid.uuid4(), uuid.uuid4()]
    dialect = postgresql.dialect()

    dense_sql = str(
        build_dense_search_statement(
            query_vector=[0.1] * 384,
            user_id=user_id,
            kb_id=kb_id,
            top_k=5,
            similarity_threshold=0.2,
            embedding_dim=384,
            document_ids=doc_ids,
        ).compile(dialect=dialect)
    )
    kw_sql = str(
        build_keyword_search_statement(
            query="hybrid search",
            user_id=user_id,
            kb_id=kb_id,
            top_k=5,
            document_ids=doc_ids,
        ).compile(dialect=dialect)
    )
    for sql in (dense_sql, kw_sql):
        assert "document_permissions" in sql
        assert "documents.owner_id =" in sql
        assert "documents.id IN" in sql


def test_unified_retrieval_applies_doc_filter_rerank_and_mmr() -> None:
    doc_a = uuid.uuid4()
    doc_b = uuid.uuid4()
    rows = [
        _chunk("pgvector cosine search guide", score=0.90, doc_id=doc_a),
        _chunk("pgvector cosine search guide copy", score=0.89, doc_id=doc_a),
        _chunk("bm25 and full text keyword search", score=0.70, doc_id=doc_b),
    ]
    repo = _FakeRepo(rows)
    settings = Settings(
        reranker_enabled=False,
        reranker_provider="none",
        reranker_candidate_k=10,
        mmr_lambda=0.6,
    )
    service = UnifiedRetrievalService(
        retrieval_repo=repo,
        query_embedding_service=QueryEmbeddingService(_FakeEmbedProvider()),
        settings=settings,
    )
    res = service.search_knowledge_base(
        kb_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        payload=SearchRequest(
            query="keyword search",
            strategy="hybrid",
            top_k=2,
            document_ids=[doc_a, doc_b],
            rerank=True,
            mmr_diversity=True,
        ),
    )
    assert res.result_count == 2
    assert res.metadata["reranked"] is True
    assert res.metadata["reranker"] == "lexical"
    assert res.metadata["mmr_applied"] is True
    assert res.metadata["document_filter_count"] == 2
    assert repo.seen_doc_ids and all(d == [doc_a, doc_b] for d in repo.seen_doc_ids)
