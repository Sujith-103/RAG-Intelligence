"""API tests for unified POST /api/v1/knowledge-bases/{kb_id}/search endpoint."""

from __future__ import annotations

import uuid
from typing import Annotated

from app.core.config import Settings
from app.core.deps import (
    get_app_settings,
    get_query_embedding_service,
    get_retrieval_repository,
    get_retrieval_service,
)
from app.retrieval.errors import QueryEmbeddingError, RetrievalError, RetrievalTimeoutError
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.schemas.retrieval import RetrievalChunkResult
from app.services.retrieval_service import UnifiedRetrievalService
from fastapi import Depends
from fastapi.testclient import TestClient


def _register_and_kb(
    client: TestClient, email: str, name: str, kb_name: str = "Search KB"
) -> tuple[dict[str, str], str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword99"},
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    user_id = reg.json()["user"]["id"]
    kb = client.post("/api/v1/knowledge-bases", headers=headers, json={"name": kb_name})
    assert kb.status_code == 201, kb.text
    return headers, user_id, kb.json()["id"]


class _MockRepoWrapper(RetrievalRepository):
    def __init__(
        self,
        real_repo: RetrievalRepository,
        *,
        dense_rows: list[RetrievalChunkResult] | None = None,
        keyword_rows: list[RetrievalChunkResult] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._real = real_repo
        self._dense_rows = dense_rows or []
        self._keyword_rows = keyword_rows or []
        self._error = error

    def user_can_access_knowledge_base(self, kb_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        return self._real.user_can_access_knowledge_base(kb_id, user_id)

    def search_dense(self, **kwargs) -> list[RetrievalChunkResult]:  # type: ignore[no-untyped-def]
        if self._error is not None:
            raise self._error
        return self._dense_rows[: kwargs["top_k"]]

    def search_keyword(self, **kwargs) -> list[RetrievalChunkResult]:  # type: ignore[no-untyped-def]
        if self._error is not None:
            raise self._error
        return self._keyword_rows[: kwargs["top_k"]]


def _sample_chunk(kb_id: str, method: str, score: float) -> RetrievalChunkResult:
    return RetrievalChunkResult(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        knowledge_base_id=uuid.UUID(kb_id),
        chunk_index=0,
        content="Reciprocal Rank Fusion combines ranked lists cleanly.",
        score=score,
        distance=round(1.0 - score, 6) if method == "dense" else None,
        source_filename="rag_notes.pdf",
        page_number=2,
        section_heading="Hybrid Retrieval",
        token_count=9,
        retrieval_method=method,  # type: ignore[arg-type]
        metadata={"source_filename": "rag_notes.pdf"},
    )


def test_search_requires_auth_and_isolates_unknown_or_foreign_kb(client: TestClient) -> None:
    fake_kb = uuid.uuid4()
    assert (
        client.post(f"/api/v1/knowledge-bases/{fake_kb}/search", json={"query": "hello"})
        .status_code
        == 401
    )

    alice_headers, _, alice_kb = _register_and_kb(client, "alice-s@example.com", "Alice")
    bob_headers, _, _ = _register_and_kb(client, "bob-s@example.com", "Bob", kb_name="Bob KB")

    assert (
        client.post(
            f"/api/v1/knowledge-bases/{fake_kb}/search",
            headers=alice_headers,
            json={"query": "hello"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/knowledge-bases/{alice_kb}/search",
            headers=bob_headers,
            json={"query": "private data"},
        ).status_code
        == 404
    )


def test_search_request_validation(client: TestClient) -> None:
    headers, _, kb_id = _register_and_kb(client, "val-s@example.com", "Val")

    assert (
        client.post(
            f"/api/v1/knowledge-bases/{kb_id}/search",
            headers=headers,
            json={"query": "   "},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/knowledge-bases/{kb_id}/search",
            headers=headers,
            json={"query": "valid", "strategy": "bm25_unknown"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/knowledge-bases/{kb_id}/search",
            headers=headers,
            json={"query": "valid", "top_k": 0},
        ).status_code
        == 422
    )


def test_search_supports_dense_keyword_hybrid_and_empty_results(client: TestClient) -> None:
    headers, _, kb_id = _register_and_kb(client, "multi-s@example.com", "Multi")
    shared_chunk = _sample_chunk(kb_id, "dense", 0.91)
    kw_chunk = RetrievalChunkResult(
        **{
            **shared_chunk.model_dump(),
            "retrieval_method": "keyword",
            "score": 0.65,
            "distance": None,
        }
    )

    def override_service(
        real_repo: Annotated[RetrievalRepository, Depends(get_retrieval_repository)],
        q_svc: Annotated[QueryEmbeddingService, Depends(get_query_embedding_service)],
        settings: Annotated[Settings, Depends(get_app_settings)],
    ) -> UnifiedRetrievalService:
        return UnifiedRetrievalService(
            retrieval_repo=_MockRepoWrapper(
                real_repo, dense_rows=[shared_chunk], keyword_rows=[kw_chunk]
            ),
            query_embedding_service=q_svc,
            settings=settings,
        )

    client.app.dependency_overrides[get_retrieval_service] = override_service  # type: ignore[attr-defined]
    try:
        for strategy in ("dense", "keyword", "hybrid"):
            resp = client.post(
                f"/api/v1/knowledge-bases/{kb_id}/search",
                headers=headers,
                json={"query": "reciprocal rank fusion", "strategy": strategy, "top_k": 5},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["strategy"] == strategy
            assert body["result_count"] == 1
            assert body["results"][0]["source_filename"] == "rag_notes.pdf"
            assert body["results"][0]["page_number"] == 2
            assert body["results"][0]["section_heading"] == "Hybrid Retrieval"
            assert body["results"][0]["retrieval_method"] == strategy
            assert "stored_filename" not in str(body)
            assert body["latency_ms"] >= 0
    finally:
        client.app.dependency_overrides.pop(get_retrieval_service, None)  # type: ignore[attr-defined]

    # Empty result set
    def override_empty(
        real_repo: Annotated[RetrievalRepository, Depends(get_retrieval_repository)],
        q_svc: Annotated[QueryEmbeddingService, Depends(get_query_embedding_service)],
        settings: Annotated[Settings, Depends(get_app_settings)],
    ) -> UnifiedRetrievalService:
        return UnifiedRetrievalService(
            retrieval_repo=_MockRepoWrapper(real_repo, dense_rows=[], keyword_rows=[]),
            query_embedding_service=q_svc,
            settings=settings,
        )

    client.app.dependency_overrides[get_retrieval_service] = override_empty  # type: ignore[attr-defined]
    try:
        empty = client.post(
            f"/api/v1/knowledge-bases/{kb_id}/search",
            headers=headers,
            json={"query": "nothing matches", "strategy": "hybrid"},
        )
        assert empty.status_code == 200
        assert empty.json()["result_count"] == 0
        assert empty.json()["results"] == []
    finally:
        client.app.dependency_overrides.pop(get_retrieval_service, None)  # type: ignore[attr-defined]


def test_search_maps_timeout_db_and_provider_errors(client: TestClient) -> None:
    headers, _, kb_id = _register_and_kb(client, "err-s@example.com", "Errors")

    def _override_error(exc: Exception):  # type: ignore[no-untyped-def]
        def _dep(
            real_repo: Annotated[RetrievalRepository, Depends(get_retrieval_repository)],
            q_svc: Annotated[QueryEmbeddingService, Depends(get_query_embedding_service)],
            settings: Annotated[Settings, Depends(get_app_settings)],
        ) -> UnifiedRetrievalService:
            return UnifiedRetrievalService(
                retrieval_repo=_MockRepoWrapper(real_repo, error=exc),
                query_embedding_service=q_svc,
                settings=settings,
            )

        return _dep

    cases = [
        (QueryEmbeddingError("Provider down."), 503, "embedding_provider_unavailable"),
        (RetrievalTimeoutError("Timed out."), 504, "retrieval_timeout"),
        (RetrievalError("DB failure."), 500, "retrieval_failed"),
    ]
    for exc, expected_status, expected_code in cases:
        client.app.dependency_overrides[get_retrieval_service] = _override_error(exc)  # type: ignore[attr-defined]
        try:
            resp = client.post(
                f"/api/v1/knowledge-bases/{kb_id}/search",
                headers=headers,
                json={"query": "test", "strategy": "dense"},
            )
            assert resp.status_code == expected_status
            assert resp.json()["error"]["code"] == expected_code
        finally:
            client.app.dependency_overrides.pop(get_retrieval_service, None)  # type: ignore[attr-defined]
