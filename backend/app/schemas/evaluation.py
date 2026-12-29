"""Pydantic schemas for evaluation datasets, test cases, and import/export payloads."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.rag.prompts import AnswerMode
from app.schemas.retrieval import RetrievalMethod

ExportFormat = Literal["json", "jsonl"]
EvaluationRunStatus = Literal["pending", "running", "completed", "failed", "cancelled"]


def _clean_text(value: str, field_name: str, max_len: int) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty.")
    return cleaned[:max_len]


def _normalize_uuid_strings(values: list[uuid.UUID]) -> list[uuid.UUID]:
    seen: set[uuid.UUID] = set()
    unique: list[uuid.UUID] = []
    for item in values:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _normalize_string_list(values: list[str], *, max_item_len: int = 200) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        val = " ".join(raw.split())[:max_item_len]
        if not val:
            continue
        key = val.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(val)
    return cleaned


class EvaluationDatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    knowledge_base_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_text(value, "Dataset name", 200)

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped[:2000] if stripped else None


class EvaluationDatasetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    knowledge_base_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        return _clean_text(value, "Dataset name", 200) if value is not None else None

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped[:2000] if stripped else None


class EvaluationCaseCreate(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    expected_answer: str | None = Field(default=None, max_length=8000)
    expected_document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    expected_chunk_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    expected_source_references: list[str] = Field(default_factory=list, max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=30)
    metadata: dict[str, object] = Field(default_factory=dict)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Evaluation query cannot be empty.")
        return cleaned

    @field_validator("expected_answer")
    @classmethod
    def _clean_answer(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("expected_document_ids", "expected_chunk_ids")
    @classmethod
    def _dedupe_uuids(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        return _normalize_uuid_strings(values)

    @field_validator("expected_source_references", "tags")
    @classmethod
    def _dedupe_strings(cls, values: list[str]) -> list[str]:
        return _normalize_string_list(values)


class EvaluationCaseUpdate(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=4000)
    expected_answer: str | None = Field(default=None, max_length=8000)
    expected_document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    expected_chunk_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    expected_source_references: list[str] | None = Field(default=None, max_length=100)
    tags: list[str] | None = Field(default=None, max_length=30)
    metadata: dict[str, object] | None = None

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Evaluation query cannot be empty.")
        return cleaned

    @field_validator("expected_document_ids", "expected_chunk_ids")
    @classmethod
    def _dedupe_uuids(cls, values: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        return _normalize_uuid_strings(values) if values is not None else None

    @field_validator("expected_source_references", "tags")
    @classmethod
    def _dedupe_strings(cls, values: list[str] | None) -> list[str] | None:
        return _normalize_string_list(values) if values is not None else None


class EvaluationCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    question: str
    expected_answer: str | None
    expected_document_ids: list[str]
    expected_chunk_ids: list[str]
    expected_source_references: list[str]
    tags: list[str]
    metadata: dict[str, object]
    created_at: datetime
    updated_at: datetime


class EvaluationCaseListResponse(BaseModel):
    items: list[EvaluationCaseResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class EvaluationDatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    name: str
    description: str | None
    case_count: int = 0
    created_at: datetime
    updated_at: datetime


class EvaluationDatasetDetailResponse(BaseModel):
    dataset: EvaluationDatasetResponse
    cases: list[EvaluationCaseResponse]
    total_cases: int


class EvaluationDatasetListResponse(BaseModel):
    items: list[EvaluationDatasetResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class EvaluationImportRequest(BaseModel):
    format: ExportFormat = "json"
    content: str = Field(min_length=1, max_length=5_242_880)


class EvaluationImportResponse(BaseModel):
    dataset_id: uuid.UUID
    imported_count: int
    total_cases: int
    items: list[EvaluationCaseResponse]


class EvaluationRunCreate(BaseModel):
    """Configuration payload to launch an evaluation run over a dataset."""

    dataset_id: uuid.UUID
    knowledge_base_id: uuid.UUID | None = None
    strategy: RetrievalMethod = "hybrid"
    top_k: int = Field(default=5, ge=1, le=50)
    similarity_threshold: float | None = Field(default=None, ge=-1.0, le=1.0)
    rerank: bool = False
    mmr_diversity: bool = False
    generate_answers: bool = False
    answer_mode: AnswerMode = "detailed"
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)


class EvaluationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    owner_id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    strategy: RetrievalMethod | str
    top_k: int
    reranker_enabled: bool
    llm_provider: str | None
    status: EvaluationRunStatus | str
    config_json: dict[str, object]
    metrics_json: dict[str, object]
    total_cases: int
    completed_cases: int
    failed_cases: int
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EvaluationRunListResponse(BaseModel):
    items: list[EvaluationRunResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class EvaluationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    item_id: uuid.UUID
    retrieved_chunk_ids_json: list[str]
    retrieved_document_ids_json: list[str]
    precision_at_k: float | None
    recall_at_k: float | None
    reciprocal_rank: float | None
    hit_at_k: float | None
    ndcg_at_k: float | None
    citation_coverage: float | None
    faithfulness_score: float | None
    faithfulness_method: str
    chunk_metrics_json: dict[str, object]
    answer_metrics_json: dict[str, object]
    retrieval_latency_ms: float | None
    generation_latency_ms: float | None
    answer_text: str | None
    error_message: str | None
    created_at: datetime


class EvaluationResultListResponse(BaseModel):
    items: list[EvaluationResultResponse]
    total: int
    page: int
    page_size: int
    has_more: bool


class EvaluationOverviewResponse(BaseModel):
    total_datasets: int
    total_runs: int
    completed_runs: int
    failed_runs: int
    active_runs: int
    latest_run: EvaluationRunResponse | None = None

