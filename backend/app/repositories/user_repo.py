"""User repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """Data access layer for User accounts."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(func.lower(User.email) == email.strip().lower())
        return self._session.execute(stmt).scalar_one_or_none()

    def create(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        settings_json: dict[str, object] | None = None,
    ) -> User:
        user = User(
            email=email.strip().lower(),
            full_name=full_name.strip(),
            password_hash=password_hash,
            settings_json=settings_json or {},
        )
        self._session.add(user)
        self._session.commit()
        self._session.refresh(user)
        return user

    def update_settings(self, user: User, updates: dict[str, object]) -> User:
        merged = dict(user.settings_json or {})
        merged.update(updates)
        user.settings_json = merged
        self._session.add(user)
        self._session.commit()
        self._session.refresh(user)
        return user
