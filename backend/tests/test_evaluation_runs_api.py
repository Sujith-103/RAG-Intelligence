"""API and lifecycle tests for Milestone 6.2 evaluation execution engine."""

from __future__ import annotations

import uuid

from app.core.config import Settings
from app.main import create_app
from app.models.document import Document, DocumentChunk
from app.providers.embedding import EmbeddingProvider
from app.providers.llm import LLMMessage, LLMProvider, LLMResponse
from app.retrieval.repository import RetrievalRepository
from app.schemas.retrieval import RetrievalChunkResult
from app.services.evaluation_runner_service import EvaluationJobExecutor, InlineEvaluationRunner
from fastapi.testclient import TestClient
from sqlalchemy import Engine, StaticPool, create_engine
from sqlalchemy.orm import Session, sessionmaker


class _MockEmbed(EmbeddingProvider):
    @property
    def model_name(self) -> str:
        return "BAAI/bge-small-en-v1.5"

    @property
    def dimensions(self) -> int:
        return 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.01] * 384 for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        _ = text
        return [0.01] * 384


class _MockLLM(LLMProvider):
    @property
    def provider_name(self) -> str:
        return "groq"

    @property
    def model_name(self) -> str:
        return "llama-3.3-70b-versatile"

    async def generate(self, messages: list[LLMMessage], *, temperature=0.2, max_tokens=None):  # type: ignore[no-untyped-def]
        _ = (messages, temperature, max_tokens)
        return LLMResponse(
            content="Reciprocal rank fusion merges ranked lists [1].",
            model=self.model_name,
            provider=self.provider_name,
            prompt_tokens=30,
            completion_tokens=10,
            latency_ms=5.0,
        )

    async def stream(self, messages: list[LLMMessage], *, temperature=0.2, max_tokens=None):  # type: ignore[no-untyped-def]
        _ = (messages, temperature, max_tokens)
        yield "Reciprocal rank fusion merges ranked lists [1]."


def _make_eval_app(
    *,
    fail_on_query: str | None = None,
) -> tuple[TestClient, Engine, dict[str, str], str, str, str]:
    from app.db.base import Base

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        environment="testing",
        jwt_secret_key="e" * 40,
        database_url="sqlite:///:memory:",
    )

    seeded: dict[str, uuid.UUID] = {}

    class _FakeRetRepo(RetrievalRepository):
        def user_can_access_knowledge_base(self, kb_id: uuid.UUID, user_id: uuid.UUID) -> bool:
            return super().user_can_access_knowledge_base(kb_id, user_id)

        def search_dense(self, **kwargs):  # type: ignore[no-untyped-def]
            if fail_on_query and fail_on_query in " ".join(str(v) for v in kwargs.values()):
                raise RuntimeError("forced failure")
            return [
                RetrievalChunkResult(
                    chunk_id=seeded["chunk_id"],
                    document_id=seeded["doc_id"],
                    knowledge_base_id=kwargs["kb_id"],
                    chunk_index=0,
                    content="Reciprocal rank fusion merges dense and keyword rankings.",
                    score=0.91,
                    source_filename="rrf.pdf",
                    page_number=1,
                    token_count=9,
                    retrieval_method="dense",
                )
            ][: kwargs["top_k"]]

        def search_keyword(self, **kwargs):  # type: ignore[no-untyped-def]
            if fail_on_query and fail_on_query in kwargs.get("query", ""):
                raise RuntimeError("forced case failure")
            return [
                RetrievalChunkResult(
                    chunk_id=seeded["chunk_id"],
                    document_id=seeded["doc_id"],
                    knowledge_base_id=kwargs["kb_id"],
                    chunk_index=0,
                    content="Reciprocal rank fusion merges dense and keyword rankings.",
                    score=0.88,
                    source_filename="rrf.pdf",
                    page_number=1,
                    token_count=9,
                    retrieval_method="keyword",
                )
            ][: kwargs["top_k"]]

    executor = EvaluationJobExecutor(
        session_factory=session_factory,
        embedding_provider=_MockEmbed(),
        llm_provider=_MockLLM(),
        settings=settings,
        retrieval_repo_factory=_FakeRetRepo,
    )
    app = create_app(
        settings=settings,
        engine=engine,
        embedding_provider=_MockEmbed(),
        llm_provider=_MockLLM(),
        evaluation_runner=InlineEvaluationRunner(executor),
    )
    client = TestClient(app)

    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "runner@example.com", "full_name": "Runner", "password": "StrongPassword99"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    uid = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}
    kb_resp = client.post("/api/v1/knowledge-bases", headers=headers, json={"name": "KB"})
    kb_id = kb_resp.json()["id"]

    doc_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    seeded["doc_id"] = doc_id
    seeded["chunk_id"] = chunk_id
    with Session(engine) as session:
        session.add(
            Document(
                id=doc_id,
                owner_id=uuid.UUID(uid),
                knowledge_base_id=uuid.UUID(kb_id),
                title="rrf.pdf",
                original_filename="rrf.pdf",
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

    return client, engine, headers, kb_id, str(doc_id), str(chunk_id)


def test_run_execution_answer_generation_overview_and_isolation() -> None:
    client, _engine, headers, kb_id, doc_id, chunk_id = _make_eval_app()

    # Create dataset & case
    ds_id = client.post(
        "/api/v1/evaluations/datasets",
        headers=headers,
        json={"name": "Golden RRF", "knowledge_base_id": kb_id},
    ).json()["id"]

    # Reject empty dataset run
    empty_run = client.post(
        "/api/v1/evaluations/runs",
        headers=headers,
        json={"dataset_id": ds_id, "strategy": "hybrid", "top_k": 5},
    )
    assert empty_run.status_code == 422

    client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/cases",
        headers=headers,
        json={
            "question": "How does RRF work?",
            "expected_answer": "Reciprocal rank fusion merges ranked lists.",
            "expected_document_ids": [doc_id],
            "expected_chunk_ids": [chunk_id],
        },
    )

    run_resp = client.post(
        "/api/v1/evaluations/runs",
        headers=headers,
        json={
            "dataset_id": ds_id,
            "strategy": "hybrid",
            "top_k": 3,
            "rerank": True,
            "mmr_diversity": True,
            "generate_answers": True,
            "answer_mode": "concise",
        },
    )
    assert run_resp.status_code == 202, run_resp.text
    run = run_resp.json()
    assert run["status"] == "completed"
    assert run["completed_cases"] == 1
    assert run["failed_cases"] == 0
    assert run["metrics_json"]["doc_mrr"]["mean"] == 1.0
    assert run["metrics_json"]["chunk_mrr"]["mean"] == 1.0
    assert run["metrics_json"]["exact_match"]["mean"] == 1.0

    # Per-case results persisted
    results = client.get(f"/api/v1/evaluations/runs/{run['id']}/results", headers=headers)
    assert results.status_code == 200
    assert results.json()["total"] == 1
    item = results.json()["items"][0]
    assert item["reciprocal_rank"] == 1.0
    assert item["faithfulness_method"] == "heuristic"
    assert item["citation_coverage"] == 1.0

    # Overview counts match real data
    overview = client.get("/api/v1/evaluations/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["total_datasets"] == 1
    assert overview.json()["completed_runs"] == 1

    # Cross-user isolation
    bob = client.post(
        "/api/v1/auth/register",
        json={"email": "bob_eval@example.com", "full_name": "Bob", "password": "StrongPassword99"},
    )
    bob_headers = {"Authorization": f"Bearer {bob.json()['access_token']}"}
    assert (
        client.get(f"/api/v1/evaluations/runs/{run['id']}", headers=bob_headers).status_code == 404
    )
    assert (
        client.get(
            f"/api/v1/evaluations/runs/{run['id']}/results", headers=bob_headers
        ).status_code
        == 404
    )


def test_run_isolates_partial_case_failure_and_blocks_duplicates() -> None:
    client, engine, headers, kb_id, doc_id, _chunk_id = _make_eval_app(fail_on_query="CRASH_CASE")
    ds_id = client.post(
        "/api/v1/evaluations/datasets",
        headers=headers,
        json={"name": "Partial Fail Set", "knowledge_base_id": kb_id},
    ).json()["id"]
    client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/cases",
        headers=headers,
        json={"question": "Good query", "expected_document_ids": [doc_id]},
    )
    client.post(
        f"/api/v1/evaluations/datasets/{ds_id}/cases",
        headers=headers,
        json={"question": "CRASH_CASE query", "expected_document_ids": [doc_id]},
    )

    run_resp = client.post(
        "/api/v1/evaluations/runs",
        headers=headers,
        json={"dataset_id": ds_id, "strategy": "keyword", "top_k": 3},
    )
    assert run_resp.status_code == 202
    body = run_resp.json()
    assert body["status"] == "completed"
    assert body["completed_cases"] == 1
    assert body["failed_cases"] == 1

    # Duplicate active-run protection (409)
    from app.models.evaluation import EvaluationRun

    with Session(engine) as session:
        session.add(
            EvaluationRun(
                owner_id=uuid.UUID(body["owner_id"]),
                dataset_id=uuid.UUID(ds_id),
                knowledge_base_id=uuid.UUID(kb_id),
                strategy="dense",
                top_k=5,
                reranker_enabled=False,
                status="running",
                config_json={
                    "similarity_threshold": None,
                    "mmr_diversity": False,
                    "generate_answers": False,
                    "answer_mode": "detailed",
                    "document_ids": None,
                },
            )
        )
        session.commit()

    dup = client.post(
        "/api/v1/evaluations/runs",
        headers=headers,
        json={"dataset_id": ds_id, "strategy": "dense", "top_k": 5},
    )
    assert dup.status_code == 409
