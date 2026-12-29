"""Evaluation dataset and test-case management endpoints (Milestone 6.1)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.core.deps import (
    get_current_user,
    get_evaluation_dataset_service,
    get_evaluation_execution_service,
)
from app.core.rate_limit import build_rate_limit_key, enforce_rate_limit
from app.models.user import User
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
    EvaluationOverviewResponse,
    EvaluationResultListResponse,
    EvaluationRunCreate,
    EvaluationRunListResponse,
    EvaluationRunResponse,
    EvaluationRunStatus,
    ExportFormat,
)
from app.services.evaluation_dataset_service import EvaluationDatasetService
from app.services.evaluation_runner_service import EvaluationExecutionService

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


@router.post(
    "/datasets",
    response_model=EvaluationDatasetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an evaluation dataset",
)
def create_dataset(
    payload: EvaluationDatasetCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> EvaluationDatasetResponse:
    return service.create_dataset(current_user.id, payload)


@router.get(
    "/datasets",
    response_model=EvaluationDatasetListResponse,
    summary="List the authenticated user's evaluation datasets",
)
def list_datasets(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
    knowledge_base_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> EvaluationDatasetListResponse:
    return service.list_datasets(
        current_user.id,
        knowledge_base_id=knowledge_base_id,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/datasets/{dataset_id}",
    response_model=EvaluationDatasetDetailResponse,
    summary="Get evaluation dataset details and test cases",
)
def get_dataset(
    dataset_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> EvaluationDatasetDetailResponse:
    return service.get_dataset_detail(dataset_id, current_user.id)


@router.patch(
    "/datasets/{dataset_id}",
    response_model=EvaluationDatasetResponse,
    summary="Update evaluation dataset metadata",
)
def update_dataset(
    dataset_id: uuid.UUID,
    payload: EvaluationDatasetUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> EvaluationDatasetResponse:
    return service.update_dataset(dataset_id, current_user.id, payload)


@router.delete(
    "/datasets/{dataset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an evaluation dataset and its test cases",
)
def delete_dataset(
    dataset_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> Response:
    service.delete_dataset(dataset_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/datasets/{dataset_id}/cases",
    response_model=EvaluationCaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a test case to an evaluation dataset",
)
def add_case(
    dataset_id: uuid.UUID,
    payload: EvaluationCaseCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> EvaluationCaseResponse:
    return service.add_case(dataset_id, current_user.id, payload)


@router.get(
    "/datasets/{dataset_id}/cases",
    response_model=EvaluationCaseListResponse,
    summary="List paginated test cases in an evaluation dataset",
)
def list_cases(
    dataset_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> EvaluationCaseListResponse:
    return service.list_cases(dataset_id, current_user.id, page=page, page_size=page_size)


@router.patch(
    "/datasets/{dataset_id}/cases/{case_id}",
    response_model=EvaluationCaseResponse,
    summary="Update a test case inside an evaluation dataset",
)
def update_case(
    dataset_id: uuid.UUID,
    case_id: uuid.UUID,
    payload: EvaluationCaseUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> EvaluationCaseResponse:
    return service.update_case(dataset_id, case_id, current_user.id, payload)


@router.delete(
    "/datasets/{dataset_id}/cases/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a test case from an evaluation dataset",
)
def delete_case(
    dataset_id: uuid.UUID,
    case_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> Response:
    service.delete_case(dataset_id, case_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/datasets/{dataset_id}/import",
    response_model=EvaluationImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import validated JSON or JSONL test cases into a dataset",
)
def import_cases(
    dataset_id: uuid.UUID,
    payload: EvaluationImportRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
) -> EvaluationImportResponse:
    return service.import_cases(dataset_id, current_user.id, payload)


@router.get(
    "/datasets/{dataset_id}/export",
    summary="Export an evaluation dataset as JSON or JSONL",
)
def export_cases(
    dataset_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
    format: Annotated[ExportFormat, Query()] = "json",
) -> Response:
    body, media_type, filename = service.export_cases(dataset_id, current_user.id, fmt=format)
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── Evaluation execution & dashboard endpoints (Milestone 6.2) ─────────────


@router.get(
    "/overview",
    response_model=EvaluationOverviewResponse,
    summary="Summary counts and latest run status for the Evaluation Dashboard",
)
def get_evaluation_overview(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationExecutionService, Depends(get_evaluation_execution_service)],
) -> EvaluationOverviewResponse:
    return service.get_overview(current_user.id)


@router.post(
    "/runs",
    response_model=EvaluationRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Launch a background evaluation run over an authorized dataset",
)
def start_evaluation_run(
    request: Request,
    payload: EvaluationRunCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationExecutionService, Depends(get_evaluation_execution_service)],
) -> EvaluationRunResponse:
    enforce_rate_limit(
        request.app.state.eval_rate_limiter,
        build_rate_limit_key("eval", request, user_id=current_user.id),
    )
    return service.start_run(current_user.id, payload)


@router.get(
    "/runs",
    response_model=EvaluationRunListResponse,
    summary="List paginated evaluation runs for the authenticated user",
)
def list_evaluation_runs(
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationExecutionService, Depends(get_evaluation_execution_service)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    status_filter: Annotated[EvaluationRunStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> EvaluationRunListResponse:
    return service.list_runs(
        current_user.id,
        dataset_id=dataset_id,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/runs/{run_id}",
    response_model=EvaluationRunResponse,
    summary="Retrieve details and aggregate metrics for an evaluation run",
)
def get_evaluation_run(
    run_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationExecutionService, Depends(get_evaluation_execution_service)],
) -> EvaluationRunResponse:
    return service.get_run(run_id, current_user.id)


@router.get(
    "/runs/{run_id}/results",
    response_model=EvaluationResultListResponse,
    summary="List paginated per-case results for an evaluation run",
)
def list_evaluation_run_results(
    run_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationExecutionService, Depends(get_evaluation_execution_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> EvaluationResultListResponse:
    return service.list_results(run_id, current_user.id, page=page, page_size=page_size)


@router.post(
    "/runs/{run_id}/cancel",
    response_model=EvaluationRunResponse,
    summary="Request cancellation of a pending or running evaluation run",
)
def cancel_evaluation_run(
    run_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[EvaluationExecutionService, Depends(get_evaluation_execution_service)],
) -> EvaluationRunResponse:
    return service.cancel_run(run_id, current_user.id)
