"""Authentication and user account endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.core.deps import get_access_token_claims, get_auth_service, get_current_user
from app.core.rate_limit import enforce_rate_limit, get_client_identifier
from app.core.security import TokenPayload
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    UserSettingsUpdate,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["authentication"])


def _rate_limit(request: Request, scope: str) -> None:
    limiter = request.app.state.auth_rate_limiter
    enforce_rate_limit(limiter, f"{scope}:{get_client_identifier(request)}")


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(
    request: Request,
    payload: RegisterRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    _rate_limit(request, "register")
    return service.register(payload)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and issue JWT access/refresh tokens",
)
def login(
    request: Request,
    payload: LoginRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    _rate_limit(request, "login")
    return service.login(payload)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate refresh token and issue new JWT tokens",
)
def refresh(
    request: Request,
    payload: RefreshRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    _rate_limit(request, "refresh")
    return service.refresh(payload.refresh_token)


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Revoke current access token (and optional refresh token)",
)
def logout(
    claims: Annotated[TokenPayload, Depends(get_access_token_claims)],
    service: Annotated[AuthService, Depends(get_auth_service)],
    payload: RefreshRequest | None = None,
) -> LogoutResponse:
    service.logout(claims, payload.refresh_token if payload else None)
    return LogoutResponse(message="Successfully logged out.")


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Retrieve the authenticated user's profile",
)
def get_me(current_user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.patch(
    "/me/settings",
    response_model=UserResponse,
    summary="Update authenticated user preferences",
)
def update_my_settings(
    payload: UserSettingsUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    return service.update_settings(current_user, payload)
