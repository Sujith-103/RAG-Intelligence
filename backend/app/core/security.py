"""Argon2id password hashing, JWT token management, and revocation registry."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings

TokenType = Literal["access", "refresh"]

_password_hasher = PasswordHash((Argon2Hasher(),))
# Precomputed hash used to equalize timing when a login email does not exist.
_DUMMY_HASH = _password_hasher.hash("dummy-timing-equalization-value")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(plain_password, password_hash)
    except Exception:
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Perform a constant-cost verification against a dummy hash."""
    verify_password(plain_password, _DUMMY_HASH)


@dataclass(frozen=True)
class TokenPayload:
    """Validated JWT claims extracted for application use."""

    subject: str
    token_type: TokenType
    jti: str
    expires_at: datetime


class TokenRevocationStore:
    """Thread-safe in-memory JTI revocation list for logout support.

    Note: For multi-worker or horizontally scaled deployments, replace with a
    shared store (e.g., PostgreSQL table or Redis) behind the same interface.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revoked: dict[str, datetime] = {}

    def revoke(self, jti: str, expires_at: datetime) -> None:
        now = datetime.now(UTC)
        with self._lock:
            self._prune(now)
            self._revoked[jti] = expires_at

    def is_revoked(self, jti: str) -> bool:
        now = datetime.now(UTC)
        with self._lock:
            self._prune(now)
            return jti in self._revoked

    def clear(self) -> None:
        with self._lock:
            self._revoked.clear()

    def _prune(self, now: datetime) -> None:
        expired = [k for k, exp in self._revoked.items() if exp <= now]
        for key in expired:
            del self._revoked[key]


token_revocation_store = TokenRevocationStore()


def create_token(
    *,
    subject: str,
    token_type: TokenType,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, TokenPayload]:
    """Create a signed JWT access or refresh token."""
    now = datetime.now(UTC)
    if expires_delta is None:
        expires_delta = (
            timedelta(minutes=settings.access_token_expire_minutes)
            if token_type == "access"  # noqa: S105
            else timedelta(days=settings.refresh_token_expire_days)
        )
    exp = now + expires_delta
    jti = str(uuid.uuid4())
    claims: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    encoded = jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, TokenPayload(subject=subject, token_type=token_type, jti=jti, expires_at=exp)


def decode_token(
    token: str,
    *,
    expected_type: TokenType,
    settings: Settings,
    check_revoked: bool = True,
) -> TokenPayload:
    """Decode, validate signature/expiry/type, and optionally check revocation."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "type", "jti", "exp"]},
        )
    except InvalidTokenError as exc:
        raise ValueError("Invalid or expired authentication token.") from exc

    token_type = claims.get("type")
    if token_type != expected_type:
        raise ValueError("Invalid token type.")

    subject = str(claims["sub"])
    jti = str(claims["jti"])
    expires_at = datetime.fromtimestamp(float(claims["exp"]), tz=UTC)

    if check_revoked and token_revocation_store.is_revoked(jti):
        raise ValueError("Authentication token has been revoked.")

    return TokenPayload(subject=subject, token_type=expected_type, jti=jti, expires_at=expires_at)
