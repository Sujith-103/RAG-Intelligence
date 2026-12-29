"""Knowledge base repository with strict owner-level scoping."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase


class KnowledgeBaseRepository:
    """Data access layer for KnowledgeBase entities."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id_for_owner(
        self, kb_id: uuid.UUID, owner_id: uuid.UUID
    ) -> KnowledgeBase | None:
        stmt = select(KnowledgeBase).where(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.owner_id == owner_id,
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def get_by_name_for_owner(
        self, name: str, owner_id: uuid.UUID
    ) -> KnowledgeBase | None:
        stmt = select(KnowledgeBase).where(
            KnowledgeBase.owner_id == owner_id,
            func.lower(KnowledgeBase.name) == name.strip().lower(),
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def list_for_owner(
        self, owner_id: uuid.UUID
    ) -> list[tuple[KnowledgeBase, int]]:
        """Return owner's knowledge bases paired with document counts (no N+1)."""
        stmt = (
            select(KnowledgeBase, func.count(Document.id))
            .outerjoin(Document, Document.knowledge_base_id == KnowledgeBase.id)
            .where(KnowledgeBase.owner_id == owner_id)
            .group_by(KnowledgeBase.id)
            .order_by(KnowledgeBase.updated_at.desc(), KnowledgeBase.name.asc())
        )
        rows = self._session.execute(stmt).all()
        return [(kb, int(count)) for kb, count in rows]

    def count_documents(self, kb_id: uuid.UUID) -> int:
        stmt = select(func.count(Document.id)).where(Document.knowledge_base_id == kb_id)
        return int(self._session.execute(stmt).scalar_one())

    def list_stored_filenames(self, kb_id: uuid.UUID, owner_id: uuid.UUID) -> list[str]:
        """Collect physical filenames belonging to a KB for safe post-commit deletion."""
        stmt = select(Document.stored_filename).where(
            Document.knowledge_base_id == kb_id,
            Document.owner_id == owner_id,
            Document.stored_filename.is_not(None),
        )
        return [name for name in self._session.execute(stmt).scalars().all() if name]

    def create(
        self,
        *,
        owner_id: uuid.UUID,
        name: str,
        description: str | None = None,
    ) -> KnowledgeBase:
        kb = KnowledgeBase(owner_id=owner_id, name=name, description=description)
        self._session.add(kb)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(kb)
        return kb

    def update(
        self,
        kb: KnowledgeBase,
        *,
        fields_to_update: dict[str, object],
    ) -> KnowledgeBase:
        for field, value in fields_to_update.items():
            setattr(kb, field, value)
        self._session.add(kb)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        self._session.refresh(kb)
        return kb

    def delete(self, kb: KnowledgeBase) -> None:
        self._session.delete(kb)
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
