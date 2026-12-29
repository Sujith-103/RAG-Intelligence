"""Owner-scoped repository for evaluation datasets and ground-truth test cases."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk, DocumentPermission
from app.models.evaluation import (
    EvaluationDataset,
    EvaluationDatasetItem,
    EvaluationResult,
    EvaluationRun,
)
from app.models.knowledge_base import KnowledgeBase


class EvaluationDatasetRepository:
    """Data access layer enforcing ownership and authorization across evaluation resources."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def user_owns_knowledge_base(self, kb_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        stmt = select(KnowledgeBase.id).where(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.owner_id == user_id,
        )
        return self._session.execute(stmt).scalar_one_or_none() is not None

    def unauthorized_document_ids(
        self, doc_ids: list[uuid.UUID], user_id: uuid.UUID
    ) -> list[uuid.UUID]:
        """Return any referenced document IDs missing or inaccessible to user_id."""
        if not doc_ids:
            return []
        shared_exists = exists(
            select(1).where(
                DocumentPermission.document_id == Document.id,
                DocumentPermission.user_id == user_id,
            )
        )
        stmt = select(Document.id).where(
            Document.id.in_(doc_ids),
            or_(Document.owner_id == user_id, shared_exists),
        )
        allowed = set(self._session.execute(stmt).scalars().all())
        return [d for d in doc_ids if d not in allowed]

    def unauthorized_chunk_ids(
        self, chunk_ids: list[uuid.UUID], user_id: uuid.UUID
    ) -> list[uuid.UUID]:
        """Return any referenced chunk IDs missing or belonging to unauthorized documents."""
        if not chunk_ids:
            return []
        shared_exists = exists(
            select(1).where(
                DocumentPermission.document_id == Document.id,
                DocumentPermission.user_id == user_id,
            )
        )
        stmt = (
            select(DocumentChunk.id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.id.in_(chunk_ids),
                or_(Document.owner_id == user_id, shared_exists),
            )
        )
        allowed = set(self._session.execute(stmt).scalars().all())
        return [c for c in chunk_ids if c not in allowed]

    def count_cases(self, dataset_id: uuid.UUID) -> int:
        stmt = select(func.count(EvaluationDatasetItem.id)).where(
            EvaluationDatasetItem.dataset_id == dataset_id
        )
        return int(self._session.execute(stmt).scalar_one())

    def get_dataset_for_owner(
        self, dataset_id: uuid.UUID, owner_id: uuid.UUID
    ) -> EvaluationDataset | None:
        stmt = select(EvaluationDataset).where(
            EvaluationDataset.id == dataset_id,
            EvaluationDataset.owner_id == owner_id,
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def list_datasets_for_owner(
        self,
        owner_id: uuid.UUID,
        *,
        knowledge_base_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[tuple[EvaluationDataset, int]], int]:
        conditions = [EvaluationDataset.owner_id == owner_id]
        if knowledge_base_id is not None:
            conditions.append(EvaluationDataset.knowledge_base_id == knowledge_base_id)

        count_stmt = select(func.count(EvaluationDataset.id)).where(*conditions)
        total = int(self._session.execute(count_stmt).scalar_one())

        offset = (page - 1) * page_size
        stmt = (
            select(EvaluationDataset, func.count(EvaluationDatasetItem.id))
            .outerjoin(
                EvaluationDatasetItem,
                EvaluationDatasetItem.dataset_id == EvaluationDataset.id,
            )
            .where(*conditions)
            .group_by(EvaluationDataset.id)
            .order_by(EvaluationDataset.updated_at.desc(), EvaluationDataset.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        rows = self._session.execute(stmt).all()
        return [(ds, int(count)) for ds, count in rows], total

    def create_dataset(
        self,
        *,
        owner_id: uuid.UUID,
        name: str,
        description: str | None,
        knowledge_base_id: uuid.UUID | None,
    ) -> EvaluationDataset:
        ds = EvaluationDataset(
            owner_id=owner_id,
            name=name,
            description=description,
            knowledge_base_id=knowledge_base_id,
        )
        self._session.add(ds)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(ds)
        return ds

    def update_dataset(
        self,
        dataset: EvaluationDataset,
        *,
        fields_to_update: dict[str, object],
    ) -> EvaluationDataset:
        for key, value in fields_to_update.items():
            setattr(dataset, key, value)
        dataset.updated_at = datetime.now(UTC)
        self._session.add(dataset)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(dataset)
        return dataset

    def delete_dataset(self, dataset: EvaluationDataset) -> None:
        self._session.delete(dataset)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

    def get_case(
        self, dataset_id: uuid.UUID, case_id: uuid.UUID
    ) -> EvaluationDatasetItem | None:
        stmt = select(EvaluationDatasetItem).where(
            EvaluationDatasetItem.id == case_id,
            EvaluationDatasetItem.dataset_id == dataset_id,
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def list_cases(
        self,
        dataset_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[EvaluationDatasetItem], int]:
        total = self.count_cases(dataset_id)
        offset = (page - 1) * page_size
        stmt = (
            select(EvaluationDatasetItem)
            .where(EvaluationDatasetItem.dataset_id == dataset_id)
            .order_by(EvaluationDatasetItem.created_at.asc(), EvaluationDatasetItem.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self._session.execute(stmt).scalars().all())
        return items, total

    def list_all_cases(self, dataset_id: uuid.UUID) -> list[EvaluationDatasetItem]:
        stmt = (
            select(EvaluationDatasetItem)
            .where(EvaluationDatasetItem.dataset_id == dataset_id)
            .order_by(EvaluationDatasetItem.created_at.asc(), EvaluationDatasetItem.id.asc())
        )
        return list(self._session.execute(stmt).scalars().all())

    def create_cases_bulk(
        self,
        dataset: EvaluationDataset,
        records: list[dict[str, object]],
    ) -> list[EvaluationDatasetItem]:
        created: list[EvaluationDatasetItem] = []
        now = datetime.now(UTC)
        for rec in records:
            item = EvaluationDatasetItem(
                dataset_id=dataset.id,
                question=str(rec["question"]),
                expected_answer=rec.get("expected_answer"),  # type: ignore[arg-type]
                expected_document_ids_json=list(rec.get("expected_document_ids_json", [])),  # type: ignore[arg-type]
                expected_chunk_ids_json=list(rec.get("expected_chunk_ids_json", [])),  # type: ignore[arg-type]
                expected_source_references_json=list(
                    rec.get("expected_source_references_json", [])  # type: ignore[arg-type]
                ),
                tags_json=list(rec.get("tags_json", [])),  # type: ignore[arg-type]
                metadata_json=dict(rec.get("metadata_json", {})),  # type: ignore[arg-type]
                created_at=now,
                updated_at=now,
            )
            self._session.add(item)
            created.append(item)
        dataset.updated_at = now
        self._session.add(dataset)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        for item in created:
            self._session.refresh(item)
        return created

    def update_case(
        self,
        dataset: EvaluationDataset,
        item: EvaluationDatasetItem,
        *,
        fields_to_update: dict[str, object],
    ) -> EvaluationDatasetItem:
        now = datetime.now(UTC)
        for key, value in fields_to_update.items():
            setattr(item, key, value)
        item.updated_at = now
        dataset.updated_at = now
        self._session.add_all([item, dataset])
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(item)
        return item

    def delete_case(self, dataset: EvaluationDataset, item: EvaluationDatasetItem) -> None:
        dataset.updated_at = datetime.now(UTC)
        self._session.add(dataset)
        self._session.delete(item)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

    # ── Evaluation runs & results (Milestone 6.2) ──────────────────────────

    def find_active_duplicate_run(
        self,
        *,
        owner_id: uuid.UUID,
        dataset_id: uuid.UUID,
        strategy: str,
        top_k: int,
        reranker_enabled: bool,
        config_json: dict[str, object],
    ) -> EvaluationRun | None:
        stmt = select(EvaluationRun).where(
            EvaluationRun.owner_id == owner_id,
            EvaluationRun.dataset_id == dataset_id,
            EvaluationRun.strategy == strategy,
            EvaluationRun.top_k == top_k,
            EvaluationRun.reranker_enabled == reranker_enabled,
            EvaluationRun.status.in_(("pending", "running")),
        )
        for run in self._session.execute(stmt).scalars().all():
            if dict(run.config_json or {}) == config_json:
                return run
        return None

    def create_run(
        self,
        *,
        owner_id: uuid.UUID,
        dataset_id: uuid.UUID,
        knowledge_base_id: uuid.UUID | None,
        strategy: str,
        top_k: int,
        reranker_enabled: bool,
        llm_provider: str | None,
        config_json: dict[str, object],
        total_cases: int,
    ) -> EvaluationRun:
        run = EvaluationRun(
            owner_id=owner_id,
            dataset_id=dataset_id,
            knowledge_base_id=knowledge_base_id,
            strategy=strategy,
            top_k=top_k,
            reranker_enabled=reranker_enabled,
            llm_provider=llm_provider,
            status="pending",
            config_json=config_json,
            metrics_json={},
            total_cases=total_cases,
            completed_cases=0,
            failed_cases=0,
        )
        self._session.add(run)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(run)
        return run

    def get_run_for_owner(self, run_id: uuid.UUID, owner_id: uuid.UUID) -> EvaluationRun | None:
        stmt = select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.owner_id == owner_id,
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def get_run_by_id(self, run_id: uuid.UUID) -> EvaluationRun | None:
        stmt = select(EvaluationRun).where(EvaluationRun.id == run_id).execution_options(
            populate_existing=True
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def list_runs_for_owner(
        self,
        owner_id: uuid.UUID,
        *,
        dataset_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[EvaluationRun], int]:
        conditions = [EvaluationRun.owner_id == owner_id]
        if dataset_id is not None:
            conditions.append(EvaluationRun.dataset_id == dataset_id)
        if status_filter is not None:
            conditions.append(EvaluationRun.status == status_filter)

        total = int(
            self._session.execute(
                select(func.count(EvaluationRun.id)).where(*conditions)
            ).scalar_one()
        )
        offset = (page - 1) * page_size
        stmt = (
            select(EvaluationRun)
            .where(*conditions)
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self._session.execute(stmt).scalars().all())
        return items, total

    def update_run(self, run: EvaluationRun, *, fields: dict[str, object]) -> EvaluationRun:
        for key, value in fields.items():
            setattr(run, key, value)
        run.updated_at = datetime.now(UTC)
        self._session.add(run)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(run)
        return run

    def add_result(self, result: EvaluationResult) -> EvaluationResult:
        self._session.add(result)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(result)
        return result

    def list_results(
        self,
        run_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[EvaluationResult], int]:
        total = int(
            self._session.execute(
                select(func.count(EvaluationResult.id)).where(EvaluationResult.run_id == run_id)
            ).scalar_one()
        )
        offset = (page - 1) * page_size
        stmt = (
            select(EvaluationResult)
            .where(EvaluationResult.run_id == run_id)
            .order_by(EvaluationResult.created_at.asc(), EvaluationResult.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self._session.execute(stmt).scalars().all())
        return items, total

    def get_overview_for_owner(self, owner_id: uuid.UUID) -> dict[str, object]:
        total_datasets = int(
            self._session.execute(
                select(func.count(EvaluationDataset.id)).where(
                    EvaluationDataset.owner_id == owner_id
                )
            ).scalar_one()
        )
        counts_rows = self._session.execute(
            select(EvaluationRun.status, func.count(EvaluationRun.id))
            .where(EvaluationRun.owner_id == owner_id)
            .group_by(EvaluationRun.status)
        ).all()
        counts = {row[0]: int(row[1]) for row in counts_rows}
        total_runs = sum(counts.values())
        latest_run = self._session.execute(
            select(EvaluationRun)
            .where(EvaluationRun.owner_id == owner_id)
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.asc())
            .limit(1)
        ).scalar_one_or_none()
        return {
            "total_datasets": total_datasets,
            "total_runs": total_runs,
            "completed_runs": counts.get("completed", 0),
            "failed_runs": counts.get("failed", 0),
            "active_runs": counts.get("pending", 0) + counts.get("running", 0),
            "latest_run": latest_run,
        }
