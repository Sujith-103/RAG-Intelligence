"""Authentication service handling registration, login, refresh, and logout."""

from __future__ import annotations

import uuid

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    TokenPayload,
    create_token,
    decode_token,
    hash_password,
    token_revocation_store,
    verify_dummy_password,
    verify_password,
)
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    UserSettingsUpdate,
)

DEFAULT_USER_SETTINGS: dict[str, object] = {
    "theme": "dark",
    "default_top_k": 5,
    "default_retrieval_strategy": "hybrid",
}


class AuthService:
    """Business logic for user identity and session lifecycle."""

    def __init__(self, user_repo: UserRepository, settings: Settings) -> None:
        self._users = user_repo
        self._settings = settings

    def register(self, payload: RegisterRequest) -> TokenResponse:
        if self._users.get_by_email(payload.email) is not None:
            raise AppError(
                "An account with this email already exists.",
                status_code=status.HTTP_409_CONFLICT,
                code="email_already_registered",
            )
        user = self._users.create(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            settings_json=dict(DEFAULT_USER_SETTINGS),
        )
        return self._issue_tokens(user)

    def login(self, payload: LoginRequest) -> TokenResponse:
        user = self._users.get_by_email(payload.email)
        if user is None:
            # Equalize timing for unknown accounts to reduce user enumeration signal.
            verify_dummy_password(payload.password)
            raise AppError(
                "Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not verify_password(payload.password, user.password_hash):
            raise AppError(
                "Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not user.is_active:
            raise AppError(
                "This account has been deactivated.",
                status_code=status.HTTP_403_FORBIDDEN,
                code="account_inactive",
            )
        return self._issue_tokens(user)

    def refresh(self, refresh_token: str) -> TokenResponse:
        try:
            claims = decode_token(
                refresh_token,
                expected_type="refresh",
                settings=self._settings,
                check_revoked=True,
            )
            user_id = uuid.UUID(claims.subject)
        except ValueError as exc:
            raise AppError(
                str(exc),
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_refresh_token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        user = self._users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise AppError(
                "Account not found or inactive.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_refresh_token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Rotate refresh token by revoking the consumed JTI.
        token_revocation_store.revoke(claims.jti, claims.expires_at)
        return self._issue_tokens(user)

    def logout(self, access_claims: TokenPayload, refresh_token: str | None = None) -> None:
        token_revocation_store.revoke(access_claims.jti, access_claims.expires_at)
        if refresh_token:
            try:
                refresh_claims = decode_token(
                    refresh_token,
                    expected_type="refresh",
                    settings=self._settings,
                    check_revoked=False,
                )
                if refresh_claims.subject == access_claims.subject:
                    token_revocation_store.revoke(refresh_claims.jti, refresh_claims.expires_at)
            except ValueError:
                # Logout remains idempotent if the refresh token is already invalid.
                pass

    def update_settings(self, user: User, payload: UserSettingsUpdate) -> UserResponse:
        updates = payload.model_dump(exclude_none=True)
        updated = self._users.update_settings(user, updates) if updates else user
        return UserResponse.model_validate(updated)

    def _issue_tokens(self, user: User) -> TokenResponse:
        access_token, _ = create_token(
            subject=str(user.id),
            token_type="access",  # noqa: S106
            settings=self._settings,
        )
        refresh_token, _ = create_token(
            subject=str(user.id),
            token_type="refresh",  # noqa: S106
            settings=self._settings,
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=self._settings.access_token_expire_minutes * 60,
            user=UserResponse.model_validate(user),
        )
