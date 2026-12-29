"""Framework-independent service for evaluation dataset CRUD and import/export."""

from __future__ import annotations

import uuid

from fastapi import status

from app.core.errors import AppError
from app.evaluation.io import (
    ExportFormat,
    parse_evaluation_cases_payload,
    serialize_evaluation_cases,
)
from app.models.evaluation import EvaluationDataset, EvaluationDatasetItem
from app.repositories.evaluation_repo import EvaluationDatasetRepository
from app.schemas.evaluation import (
    EvaluationCaseCreate,
    EvaluationCaseListResponse,
    EvaluationCaseResponse,
    EvaluationCaseUpdate,
    EvaluationDatasetCreate,
    EvaluationDatasetDetailResponse,
    EvaluationDatasetListResponse,
    EvaluationDatasetResponse,
    EvaluationDatasetUpdate,
    EvaluationImportRequest,
    EvaluationImportResponse,
)


def _to_dataset_response(ds: EvaluationDataset, case_count: int) -> EvaluationDatasetResponse:
    return EvaluationDatasetResponse(
        id=ds.id,
        owner_id=ds.owner_id,
        knowledge_base_id=ds.knowledge_base_id,
        name=ds.name,
        description=ds.description,
        case_count=case_count,
        created_at=ds.created_at,
        updated_at=ds.updated_at,
    )


def _to_case_response(item: EvaluationDatasetItem) -> EvaluationCaseResponse:
    return EvaluationCaseResponse(
        id=item.id,
        dataset_id=item.dataset_id,
        question=item.question,
        expected_answer=item.expected_answer,
        expected_document_ids=list(item.expected_document_ids_json or []),
        expected_chunk_ids=list(item.expected_chunk_ids_json or []),
        expected_source_references=list(item.expected_source_references_json or []),
        tags=list(item.tags_json or []),
        metadata=dict(item.metadata_json or {}),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _case_to_db_record(payload: EvaluationCaseCreate) -> dict[str, object]:
    return {
        "question": payload.question,
        "expected_answer": payload.expected_answer,
        "expected_document_ids_json": [str(u) for u in payload.expected_document_ids],
        "expected_chunk_ids_json": [str(u) for u in payload.expected_chunk_ids],
        "expected_source_references_json": list(payload.expected_source_references),
        "tags_json": list(payload.tags),
        "metadata_json": dict(payload.metadata),
    }


def _case_to_export_dict(item: EvaluationDatasetItem) -> dict[str, object]:
    return {
        "id": str(item.id),
        "question": item.question,
        "expected_answer": item.expected_answer,
        "expected_document_ids": list(item.expected_document_ids_json or []),
        "expected_chunk_ids": list(item.expected_chunk_ids_json or []),
        "expected_source_references": list(item.expected_source_references_json or []),
        "tags": list(item.tags_json or []),
        "metadata": dict(item.metadata_json or {}),
    }


class EvaluationDatasetService:
    """Enforces user ownership, reference authorization, and atomic dataset operations."""

    def __init__(self, repo: EvaluationDatasetRepository) -> None:
        self._repo = repo

    def _require_dataset(self, dataset_id: uuid.UUID, user_id: uuid.UUID) -> EvaluationDataset:
        ds = self._repo.get_dataset_for_owner(dataset_id, user_id)
        if ds is None:
            raise AppError(
                "Evaluation dataset not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_dataset_not_found",
            )
        return ds

    def _verify_kb_ownership(self, kb_id: uuid.UUID | None, user_id: uuid.UUID) -> None:
        if kb_id is not None and not self._repo.user_owns_knowledge_base(kb_id, user_id):
            raise AppError(
                "Knowledge base not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="knowledge_base_not_found",
            )

    def _verify_reference_access(
        self,
        *,
        user_id: uuid.UUID,
        document_ids: list[uuid.UUID],
        chunk_ids: list[uuid.UUID],
    ) -> None:
        bad_docs = self._repo.unauthorized_document_ids(document_ids, user_id)
        if bad_docs:
            raise AppError(
                "One or more expected_document_ids do not exist or are not accessible.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="unauthorized_document_reference",
            )
        bad_chunks = self._repo.unauthorized_chunk_ids(chunk_ids, user_id)
        if bad_chunks:
            raise AppError(
                "One or more expected_chunk_ids do not exist or are not accessible.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="unauthorized_chunk_reference",
            )

    def create_dataset(
        self, user_id: uuid.UUID, payload: EvaluationDatasetCreate
    ) -> EvaluationDatasetResponse:
        self._verify_kb_ownership(payload.knowledge_base_id, user_id)
        ds = self._repo.create_dataset(
            owner_id=user_id,
            name=payload.name,
            description=payload.description,
            knowledge_base_id=payload.knowledge_base_id,
        )
        return _to_dataset_response(ds, 0)

    def list_datasets(
        self,
        user_id: uuid.UUID,
        *,
        knowledge_base_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> EvaluationDatasetListResponse:
        rows, total = self._repo.list_datasets_for_owner(
            user_id,
            knowledge_base_id=knowledge_base_id,
            page=page,
            page_size=page_size,
        )
        items = [_to_dataset_response(ds, count) for ds, count in rows]
        return EvaluationDatasetListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def get_dataset_detail(
        self, dataset_id: uuid.UUID, user_id: uuid.UUID, *, page_size: int = 100
    ) -> EvaluationDatasetDetailResponse:
        ds = self._require_dataset(dataset_id, user_id)
        cases, total = self._repo.list_cases(ds.id, page=1, page_size=page_size)
        return EvaluationDatasetDetailResponse(
            dataset=_to_dataset_response(ds, total),
            cases=[_to_case_response(c) for c in cases],
            total_cases=total,
        )

    def update_dataset(
        self,
        dataset_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: EvaluationDatasetUpdate,
    ) -> EvaluationDatasetResponse:
        ds = self._require_dataset(dataset_id, user_id)
        fields: dict[str, object] = {}
        data = payload.model_dump(exclude_unset=True)
        if "name" in data and data["name"] is not None:
            fields["name"] = data["name"]
        if "description" in data:
            fields["description"] = data["description"]
        if "knowledge_base_id" in data:
            kb_id: uuid.UUID | None = data["knowledge_base_id"]
            self._verify_kb_ownership(kb_id, user_id)
            fields["knowledge_base_id"] = kb_id
        updated = self._repo.update_dataset(ds, fields_to_update=fields) if fields else ds
        return _to_dataset_response(updated, self._repo.count_cases(updated.id))

    def delete_dataset(self, dataset_id: uuid.UUID, user_id: uuid.UUID) -> None:
        ds = self._require_dataset(dataset_id, user_id)
        self._repo.delete_dataset(ds)

    def add_case(
        self,
        dataset_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: EvaluationCaseCreate,
    ) -> EvaluationCaseResponse:
        ds = self._require_dataset(dataset_id, user_id)
        self._verify_reference_access(
            user_id=user_id,
            document_ids=payload.expected_document_ids,
            chunk_ids=payload.expected_chunk_ids,
        )
        created = self._repo.create_cases_bulk(ds, [_case_to_db_record(payload)])
        return _to_case_response(created[0])

    def list_cases(
        self,
        dataset_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> EvaluationCaseListResponse:
        ds = self._require_dataset(dataset_id, user_id)
        items, total = self._repo.list_cases(ds.id, page=page, page_size=page_size)
        return EvaluationCaseListResponse(
            items=[_to_case_response(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            has_more=(page * page_size) < total,
        )

    def update_case(
        self,
        dataset_id: uuid.UUID,
        case_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: EvaluationCaseUpdate,
    ) -> EvaluationCaseResponse:
        ds = self._require_dataset(dataset_id, user_id)
        item = self._repo.get_case(ds.id, case_id)
        if item is None:
            raise AppError(
                "Evaluation test case not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_case_not_found",
            )
        data = payload.model_dump(exclude_unset=True)
        doc_ids: list[uuid.UUID] = data.get("expected_document_ids") or []
        chunk_ids: list[uuid.UUID] = data.get("expected_chunk_ids") or []
        if "expected_document_ids" in data or "expected_chunk_ids" in data:
            self._verify_reference_access(
                user_id=user_id,
                document_ids=doc_ids,
                chunk_ids=chunk_ids,
            )

        fields: dict[str, object] = {}
        if "question" in data and data["question"] is not None:
            fields["question"] = data["question"]
        if "expected_answer" in data:
            fields["expected_answer"] = data["expected_answer"]
        if "expected_document_ids" in data and data["expected_document_ids"] is not None:
            fields["expected_document_ids_json"] = [str(u) for u in doc_ids]
        if "expected_chunk_ids" in data and data["expected_chunk_ids"] is not None:
            fields["expected_chunk_ids_json"] = [str(u) for u in chunk_ids]
        if (
            "expected_source_references" in data
            and data["expected_source_references"] is not None
        ):
            fields["expected_source_references_json"] = list(data["expected_source_references"])
        if "tags" in data and data["tags"] is not None:
            fields["tags_json"] = list(data["tags"])
        if "metadata" in data and data["metadata"] is not None:
            fields["metadata_json"] = dict(data["metadata"])

        updated = self._repo.update_case(ds, item, fields_to_update=fields) if fields else item
        return _to_case_response(updated)

    def delete_case(
        self,
        dataset_id: uuid.UUID,
        case_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        ds = self._require_dataset(dataset_id, user_id)
        item = self._repo.get_case(ds.id, case_id)
        if item is None:
            raise AppError(
                "Evaluation test case not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="evaluation_case_not_found",
            )
        self._repo.delete_case(ds, item)

    def import_cases(
        self,
        dataset_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: EvaluationImportRequest,
    ) -> EvaluationImportResponse:
        ds = self._require_dataset(dataset_id, user_id)
        try:
            parsed_cases = parse_evaluation_cases_payload(
                payload.content, fmt=payload.format
            )
        except ValueError as exc:
            raise AppError(
                str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="invalid_evaluation_import",
            ) from exc

        all_doc_ids = list({d for case in parsed_cases for d in case.expected_document_ids})
        all_chunk_ids = list({c for case in parsed_cases for c in case.expected_chunk_ids})
        self._verify_reference_access(
            user_id=user_id,
            document_ids=all_doc_ids,
            chunk_ids=all_chunk_ids,
        )

        created = self._repo.create_cases_bulk(
            ds, [_case_to_db_record(case) for case in parsed_cases]
        )
        total = self._repo.count_cases(ds.id)
        return EvaluationImportResponse(
            dataset_id=ds.id,
            imported_count=len(created),
            total_cases=total,
            items=[_to_case_response(item) for item in created],
        )

    def export_cases(
        self,
        dataset_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        fmt: ExportFormat = "json",
    ) -> tuple[str, str, str]:
        ds = self._require_dataset(dataset_id, user_id)
        items = self._repo.list_all_cases(ds.id)
        serialized = serialize_evaluation_cases(
            [_case_to_export_dict(item) for item in items],
            fmt=fmt,
        )
        media_type = "application/json" if fmt == "json" else "application/x-ndjson"
        filename = f"eval-dataset-{ds.id}.{fmt}"
        return serialized, media_type, filename
