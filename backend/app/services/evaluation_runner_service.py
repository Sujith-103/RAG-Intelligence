"""Evaluation execution engine decoupling run orchestration from FastAPI requests."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Protocol

from fastapi import status
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.core.observability import metrics_collector, summarize_latencies
from app.evaluation.aggregation import aggregate_case_results
from app.evaluation.answer_metrics import AnswerEvaluator
from app.evaluation.retrieval_metrics import RetrievalEvaluator
from app.evaluation.types import (
    AnswerEvalInput,
    CaseEvaluationResult,
    RetrievalEvalInput,
)
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.providers.embedding import EmbeddingProvider
from app.providers.llm import LLMProvider
from app.repositories.evaluation_repo import EvaluationDatasetRepository
from app.retrieval.query_embedding import QueryEmbeddingService
from app.retrieval.repository import RetrievalRepository
from app.schemas.evaluation import (
    EvaluationOverviewResponse,
    EvaluationResultListResponse,
    EvaluationResultResponse,
    EvaluationRunCreate,
    EvaluationRunListResponse,
    EvaluationRunResponse,
)
from app.schemas.rag import RAGGenerationRequest
from app.schemas.retrieval import SearchRequest
from app.services.rag_service import RAGOrchestrationService
from app.services.retrieval_service import UnifiedRetrievalService

logger = logging.getLogger(__name__)


def _to_run_response(run: EvaluationRun) -> EvaluationRunResponse:
    return EvaluationRunResponse(
        id=run.id,
        dataset_id=run.dataset_id,
        owner_id=run.owner_id,
        knowledge_base_id=run.knowledge_base_id,
        strategy=run.strategy,
        top_k=run.top_k,
        reranker_enabled=run.reranker_enabled,
        llm_provider=run.llm_provider,
        status=run.status,
        config_json=dict(run.config_json or {}),
        metrics_json=dict(run.metrics_json or {}),
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        failed_cases=run.failed_cases,
        error_message=run.error_message,
        started_at=run.started_at,
        completed_at=run.completed_at,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def _to_result_response(result: EvaluationResult) -> EvaluationResultResponse:
    return EvaluationResultResponse(
        id=result.id,
        run_id=result.run_id,
        item_id=result.item_id,
        retrieved_chunk_ids_json=list(result.retrieved_chunk_ids_json or []),
        retrieved_document_ids_json=list(result.retrieved_document_ids_json or []),
        precision_at_k=result.precision_at_k,
        recall_at_k=result.recall_at_k,
        reciprocal_rank=result.reciprocal_rank,
        hit_at_k=result.hit_at_k,
        ndcg_at_k=result.ndcg_at_k,
        citation_coverage=result.citation_coverage,
        faithfulness_score=result.faithfulness_score,
        faithfulness_method=result.faithfulness_method,
        chunk_metrics_json=dict(result.chunk_metrics_json or {}),
        answer_metrics_json=dict(result.answer_metrics_json or {}),
        retrieval_latency_ms=result.retrieval_latency_ms,
        generation_latency_ms=result.generation_latency_ms,
        answer_text=result.answer_text,
        error_message=result.error_message,
        created_at=result.created_at,
    )


class EvaluationRunner(Protocol):
    """Pluggable execution abstraction (swap for a durable queue in multi-node prod)."""

    def submit(self, run_id: uuid.UUID) -> None: ...

    def shutdown(self, wait: bool = True) -> None: ...


class EvaluationJobExecutor:
    """Executes persisted evaluation runs using short-lived DB sessions."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        embedding_provider: EmbeddingProvider,
        llm_provider: LLMProvider,
        settings: Settings,
        retrieval_repo_factory: type[RetrievalRepository] = RetrievalRepository,
    ) -> None:
        self._session_factory = session_factory
        self._embedder = embedding_provider
        self._llm = llm_provider
        self._settings = settings
        self._retrieval_repo_factory = retrieval_repo_factory
        self._retrieval_evaluator = RetrievalEvaluator()
        self._answer_evaluator = AnswerEvaluator()

    def execute_run(self, run_id: uuid.UUID) -> None:
        """Run all authorized test cases for run_id, isolating per-case failures."""
        start_wall = time.perf_counter()
        with self._session_factory() as session:
            repo = EvaluationDatasetRepository(session)
            run = repo.get_run_by_id(run_id)
            if run is None or run.status == "cancelled":
                return
            if run.status not in ("pending",):
                return

            kb_id = run.knowledge_base_id
            owner_id = run.owner_id
            dataset_id = run.dataset_id
            strategy = run.strategy
            top_k = run.top_k
            rerank = bool(run.reranker_enabled)
            config = dict(run.config_json or {})
            cases = repo.list_all_cases(dataset_id)

            repo.update_run(
                run,
                fields={
                    "status": "running",
                    "started_at": datetime.now(UTC),
                    "total_cases": len(cases),
                },
            )

        if kb_id is None:
            self._fail_run(run_id, "Knowledge base is no longer available for this run.")
            return

        generate_answers = bool(config.get("generate_answers", False))
        mmr_diversity = bool(config.get("mmr_diversity", False))
        answer_mode = str(config.get("answer_mode", "detailed"))
        sim_threshold = config.get("similarity_threshold")
        raw_doc_ids = config.get("document_ids")
        doc_ids = [uuid.UUID(d) for d in raw_doc_ids] if isinstance(raw_doc_ids, list) else None

        case_evals: list[CaseEvaluationResult] = []
        retrieval_latencies: list[float] = []
        generation_latencies: list[float] = []
        completed = 0
        failed = 0
        cancelled = False

        for item in cases:
            with self._session_factory() as session:
                repo = EvaluationDatasetRepository(session)
                current = repo.get_run_by_id(run_id)
                if current is None:
                    return
                if current.status == "cancelled":
                    cancelled = True
                    break

                try:
                    ret_repo = self._retrieval_repo_factory(session)
                    q_embedder = QueryEmbeddingService(
                        self._embedder,
                        expected_dim=self._settings.embedding_dim,
                        max_query_chars=self._settings.retrieval_max_query_chars,
                    )
                    retrieval_svc = UnifiedRetrievalService(
                        retrieval_repo=ret_repo,
                        query_embedding_service=q_embedder,
                        settings=self._settings,
                    )

                    search_resp = retrieval_svc.search_knowledge_base(
                        kb_id=kb_id,
                        user_id=owner_id,
                        payload=SearchRequest(
                            query=item.question,
                            strategy=strategy,  # type: ignore[arg-type]
                            top_k=top_k,
                            similarity_threshold=(
                                float(sim_threshold)
                                if isinstance(sim_threshold, (int, float))
                                else None
                            ),
                            document_ids=doc_ids,
                            rerank=rerank,
                            mmr_diversity=mmr_diversity,
                        ),
                    )
                    ret_doc_ids = [str(r.document_id) for r in search_resp.results]
                    ret_chunk_ids = [str(r.chunk_id) for r in search_resp.results]
                    ret_latency = float(search_resp.latency_ms)
                    retrieval_latencies.append(ret_latency)
                    metrics_collector.record_latency("retrieval_ms", ret_latency)

                    ret_metrics = self._retrieval_evaluator.evaluate(
                        RetrievalEvalInput(
                            retrieved_document_ids=ret_doc_ids,
                            expected_document_ids=list(item.expected_document_ids_json or []),
                            retrieved_chunk_ids=ret_chunk_ids,
                            expected_chunk_ids=list(item.expected_chunk_ids_json or []),
                            k=top_k,
                        )
                    )

                    ans_metrics = None
                    ans_text: str | None = None
                    gen_latency: float | None = None
                    cit_coverage: float | None = None
                    faithfulness_score: float | None = None
                    faithfulness_method = "none"

                    if generate_answers:
                        rag_svc = RAGOrchestrationService(
                            retrieval_service=retrieval_svc,
                            llm_provider=self._llm,
                            settings=self._settings,
                        )
                        rag_resp = asyncio.run(
                            rag_svc.answer(
                                kb_id=kb_id,
                                user_id=owner_id,
                                request=RAGGenerationRequest(
                                    question=item.question,
                                    strategy=strategy,  # type: ignore[arg-type]
                                    answer_mode=answer_mode,  # type: ignore[arg-type]
                                    top_k=top_k,
                                    similarity_threshold=(
                                        float(sim_threshold)
                                        if isinstance(sim_threshold, (int, float))
                                        else None
                                    ),
                                    document_ids=doc_ids,
                                    rerank=rerank,
                                    mmr_diversity=mmr_diversity,
                                ),
                            )
                        )
                        ans_text = rag_resp.answer
                        gen_latency = float(rag_resp.generation_latency_ms)
                        generation_latencies.append(gen_latency)
                        metrics_collector.record_latency("generation_ms", gen_latency)

                        ans_metrics = self._answer_evaluator.evaluate(
                            AnswerEvalInput(
                                question=item.question,
                                answer_text=ans_text,
                                expected_answer=item.expected_answer,
                                context_texts=[r.content for r in search_resp.results],
                                context_chunk_count=len(search_resp.results),
                                cited_document_ids=[str(c.document_id) for c in rag_resp.citations],
                                cited_chunk_ids=[str(c.chunk_id) for c in rag_resp.citations],
                                cited_source_references=[
                                    c.source_filename for c in rag_resp.citations
                                ],
                                expected_document_ids=list(item.expected_document_ids_json or []),
                                expected_chunk_ids=list(item.expected_chunk_ids_json or []),
                                expected_source_references=list(
                                    item.expected_source_references_json or []
                                ),
                            )
                        )
                        cit_coverage = ans_metrics.citation_coverage
                        faithfulness_score = ans_metrics.groundedness_score
                        faithfulness_method = ans_metrics.groundedness_method

                    case_evals.append(
                        CaseEvaluationResult(
                            item_id=str(item.id),
                            retrieval=ret_metrics,
                            answer=ans_metrics,
                        )
                    )
                    repo.add_result(
                        EvaluationResult(
                            run_id=run_id,
                            item_id=item.id,
                            retrieved_chunk_ids_json=ret_chunk_ids,
                            retrieved_document_ids_json=ret_doc_ids,
                            precision_at_k=ret_metrics.doc_precision_at_k,
                            recall_at_k=ret_metrics.doc_recall_at_k,
                            reciprocal_rank=ret_metrics.doc_mrr,
                            hit_at_k=ret_metrics.doc_hit_rate_at_k,
                            ndcg_at_k=ret_metrics.doc_ndcg_at_k,
                            citation_coverage=cit_coverage,
                            faithfulness_score=faithfulness_score,
                            faithfulness_method=faithfulness_method,
                            chunk_metrics_json={
                                "precision_at_k": ret_metrics.chunk_precision_at_k,
                                "recall_at_k": ret_metrics.chunk_recall_at_k,
                                "mrr": ret_metrics.chunk_mrr,
                                "hit_rate_at_k": ret_metrics.chunk_hit_rate_at_k,
                                "ndcg_at_k": ret_metrics.chunk_ndcg_at_k,
                            },
                            answer_metrics_json=(
                                {
                                    "exact_match": ans_metrics.exact_match,
                                    "token_f1": ans_metrics.token_f1,
                                    "answer_relevance_lexical": (
                                        ans_metrics.answer_relevance_lexical
                                    ),
                                    "unsupported_claim_ratio": ans_metrics.unsupported_claim_ratio,
                                    "citation_precision": ans_metrics.citation_precision,
                                    "citation_recall": ans_metrics.citation_recall,
                                    "notes": ans_metrics.notes,
                                }
                                if ans_metrics is not None
                                else {}
                            ),
                            retrieval_latency_ms=ret_latency,
                            generation_latency_ms=gen_latency,
                            answer_text=ans_text,
                        )
                    )
                    completed += 1
                    repo.update_run(
                        current,
                        fields={"completed_cases": completed, "failed_cases": failed},
                    )
                except Exception as exc:
                    failed += 1
                    metrics_collector.increment("evaluation_case_errors")
                    safe_msg = (
                        exc.message
                        if isinstance(exc, AppError)
                        else f"Case failed ({exc.__class__.__name__})."
                    )
                    logger.warning(
                        "Evaluation case %s in run %s failed (%s).",
                        item.id,
                        run_id,
                        exc.__class__.__name__,
                    )
                    repo.add_result(
                        EvaluationResult(
                            run_id=run_id,
                            item_id=item.id,
                            retrieved_chunk_ids_json=[],
                            retrieved_document_ids_json=[],
                            faithfulness_method="none",
                            error_message=safe_msg[:500],
                        )
                    )
                    repo.update_run(
                        current,
                        fields={"completed_cases": completed, "failed_cases": failed},
                    )

        duration_ms = round((time.perf_counter() - start_wall) * 1000.0, 2)
        metrics_collector.record_latency("evaluation_run_ms", duration_ms)

        agg = aggregate_case_results(case_evals)
        summary_dict: dict[str, object] = {
            name: {
                "count": s.count,
                "mean": s.mean,
                "min": s.min_value,
                "max": s.max_value,
                "median": s.median,
            }
            for name, s in agg.items()
        }
        summary_dict["latency"] = {
            "total_duration_ms": duration_ms,
            "retrieval": summarize_latencies(retrieval_latencies).to_dict(),
            "generation": summarize_latencies(generation_latencies).to_dict(),
        }

        with self._session_factory() as session:
            repo = EvaluationDatasetRepository(session)
            run = repo.get_run_by_id(run_id)
            if run is None:
                return
            if cancelled or run.status == "cancelled":
                metrics_collector.increment("evaluation_runs_cancelled")
                repo.update_run(
                    run,
                    fields={
                        "metrics_json": summary_dict,
                        "completed_at": datetime.now(UTC),
                    },
                )
                return

            final_status = "failed" if (cases and completed == 0 and failed > 0) else "completed"
            metrics_collector.increment(f"evaluation_runs_{final_status}")
            repo.update_run(
                run,
                fields={
                    "status": final_status,
                    "metrics_json": summary_dict,
                    "completed_cases": completed,
                    "failed_cases": failed,
                    "error_message": (
                        "All evaluation test cases failed." if final_status == "failed" else None
                    ),
                    "completed_at": datetime.now(UTC),
                },
            )

    def _fail_run(self, run_id: uuid.UUID, message: str) -> None:
        metrics_collector.increment("evaluation_runs_failed")
        with self._session_factory() as session:
            repo = EvaluationDatasetRepository(session)
            run = repo.get_run_by_id(run_id)
            if run is not None:
                repo.update_run(
                    run,
                    fields={
                        "status": "failed",
                        "error_message": message[:500],
                        "completed_at": datetime.now(UTC),
                    },
                )


class InlineEvaluationRunner:
    """Runs evaluations synchronously on submit (used in deterministic tests)."""

    def __init__(self, executor: EvaluationJobExecutor) -> None:
        self._executor = executor

    def submit(self, run_id: uuid.UUID) -> None:
        self._executor.execute_run(run_id)

    def shutdown(self, wait: bool = True) -> None:
        _ = wait


class ThreadPoolEvaluationRunner:
    """Runs evaluations asynchronously on a bounded stdlib thread pool (single-node)."""

    def __init__(self, executor: EvaluationJobExecutor, *, max_workers: int = 2) -> None:
        self._executor = executor
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="eval-worker")

    def submit(self, run_id: uuid.UUID) -> None:
        self._pool.submit(self._executor.execute_run, run_id)

    def shutdown(self, wait: bool = True) -> None:
        self._pool.shutdown(wait=wait)


class EvaluationExecutionService:
    """Validates, deduplicates, dispatches, and exposes persisted evaluation runs."""

    def __init__(
        self,
        *,
        repo: EvaluationDatasetRepository,
        runner: EvaluationRunner,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._runner = runner
        self._settings = settings

    def start_run(
        self, user_id: uuid.UUID, payload: EvaluationRunCreate
    ) -> EvaluationRunResponse:
        ds = self._repo.get_dataset_for_owner(payload.dataset_id, user_id)
        if ds is None:
            raise AppError(
                "Evaluation dataset not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_dataset_not_found",
            )

        kb_id = payload.knowledge_base_id or ds.knowledge_base_id
        if kb_id is None:
            raise AppError(
                "A knowledge_base_id is required to execute an evaluation run.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="knowledge_base_required",
            )
        if not self._repo.user_owns_knowledge_base(kb_id, user_id):
            raise AppError(
                "Knowledge base not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="knowledge_base_not_found",
            )

        if payload.top_k > self._settings.retrieval_max_top_k:
            raise AppError(
                f"top_k cannot exceed configured limit of {self._settings.retrieval_max_top_k}.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="invalid_top_k",
            )

        if payload.document_ids:
            bad = self._repo.unauthorized_document_ids(payload.document_ids, user_id)
            if bad:
                raise AppError(
                    "One or more document_ids do not exist or are not accessible.",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    code="unauthorized_document_reference",
                )

        total_cases = self._repo.count_cases(ds.id)
        if total_cases == 0:
            raise AppError(
                "Cannot execute an evaluation run on an empty dataset.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="empty_evaluation_dataset",
            )

        config_json: dict[str, object] = {
            "similarity_threshold": payload.similarity_threshold,
            "mmr_diversity": payload.mmr_diversity,
            "generate_answers": payload.generate_answers,
            "answer_mode": payload.answer_mode,
            "document_ids": (
                [str(d) for d in payload.document_ids] if payload.document_ids else None
            ),
        }
        dup = self._repo.find_active_duplicate_run(
            owner_id=user_id,
            dataset_id=ds.id,
            strategy=payload.strategy,
            top_k=payload.top_k,
            reranker_enabled=payload.rerank,
            config_json=config_json,
        )
        if dup is not None:
            raise AppError(
                "An identical evaluation run is already pending or running.",
                status_code=status.HTTP_409_CONFLICT,
                code="duplicate_active_run",
            )

        run = self._repo.create_run(
            owner_id=user_id,
            dataset_id=ds.id,
            knowledge_base_id=kb_id,
            strategy=payload.strategy,
            top_k=payload.top_k,
            reranker_enabled=payload.rerank,
            llm_provider=self._settings.llm_provider if payload.generate_answers else None,
            config_json=config_json,
            total_cases=total_cases,
        )
        self._runner.submit(run.id)
        # Re-read in case an inline runner finished synchronously.
        refreshed = self._repo.get_run_by_id(run.id) or run
        return _to_run_response(refreshed)

    def list_runs(
        self,
        user_id: uuid.UUID,
        *,
        dataset_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> EvaluationRunListResponse:
        items, total = self._repo.list_runs_for_owner(
            user_id,
            dataset_id=dataset_id,
            status_filter=status_filter,
            page=page,
            page_size=page_size,
        )
        return EvaluationRunListResponse(
            items=[_to_run_response(r) for r in items],
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def get_run(self, run_id: uuid.UUID, user_id: uuid.UUID) -> EvaluationRunResponse:
        run = self._repo.get_run_for_owner(run_id, user_id)
        if run is None:
            raise AppError(
                "Evaluation run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_run_not_found",
            )
        return _to_run_response(run)

    def cancel_run(self, run_id: uuid.UUID, user_id: uuid.UUID) -> EvaluationRunResponse:
        run = self._repo.get_run_for_owner(run_id, user_id)
        if run is None:
            raise AppError(
                "Evaluation run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_run_not_found",
            )
        if run.status in ("completed", "failed", "cancelled"):
            return _to_run_response(run)
        updated = self._repo.update_run(
            run,
            fields={"status": "cancelled", "completed_at": datetime.now(UTC)},
        )
        return _to_run_response(updated)

    def list_results(
        self,
        run_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> EvaluationResultListResponse:
        run = self._repo.get_run_for_owner(run_id, user_id)
        if run is None:
            raise AppError(
                "Evaluation run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_run_not_found",
            )
        items, total = self._repo.list_results(run.id, page=page, page_size=page_size)
        return EvaluationResultListResponse(
            items=[_to_result_response(r) for r in items],
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def get_overview(self, user_id: uuid.UUID) -> EvaluationOverviewResponse:
        data = self._repo.get_overview_for_owner(user_id)
        latest: EvaluationRun | None = data["latest_run"]  # type: ignore[assignment]
        return EvaluationOverviewResponse(
            total_datasets=int(data["total_datasets"]),  # type: ignore[arg-type]
            total_runs=int(data["total_runs"]),  # type: ignore[arg-type]
            completed_runs=int(data["completed_runs"]),  # type: ignore[arg-type]
            failed_runs=int(data["failed_runs"]),  # type: ignore[arg-type]
            active_runs=int(data["active_runs"]),  # type: ignore[arg-type]
            latest_run=_to_run_response(latest) if latest is not None else None,
        )
