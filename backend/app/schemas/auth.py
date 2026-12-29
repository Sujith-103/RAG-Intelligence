"""Authentication and user profile schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _normalize_email(value: str) -> str:
    return value.strip().lower()


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        return _normalize_email(value) if isinstance(value, str) else value

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Full name must contain at least 2 characters.")
        return cleaned

    @field_validator("password")
    @classmethod
    def _check_password_strength(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must include at least one letter and one number.")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        return _normalize_email(value) if isinstance(value, str) else value


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=4096)


class UserSettingsUpdate(BaseModel):
    theme: Literal["dark", "light", "system"] | None = None
    default_top_k: int | None = Field(default=None, ge=1, le=20)
    default_retrieval_strategy: Literal["dense", "keyword", "hybrid"] | None = None
    default_answer_mode: (
        Literal["concise", "detailed", "summarize", "compare", "explain"] | None
    ) = None
    default_rerank_enabled: bool | None = None
    default_response_length: Literal["short", "balanced", "comprehensive"] | None = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    settings_json: dict[str, object]
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int
    user: UserResponse


class LogoutResponse(BaseModel):
    message: str
