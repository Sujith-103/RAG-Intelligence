"""Tests for Argon2id password hashing, JWT tokens, and rate limiting."""

from __future__ import annotations

from datetime import timedelta

import pytest
from app.core.config import Settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import (
    create_token,
    decode_token,
    hash_password,
    token_revocation_store,
    verify_password,
)


def test_argon2id_hash_and_verify() -> None:
    hashed = hash_password("StrongPass123")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPass123", hashed) is True
    assert verify_password("WrongPass123", hashed) is False
    assert verify_password("StrongPass123", "not-a-valid-hash") is False


def test_jwt_create_and_decode_roundtrip(test_settings: Settings) -> None:
    token, created = create_token(
        subject="user-123", token_type="access", settings=test_settings
    )
    decoded = decode_token(token, expected_type="access", settings=test_settings)
    assert decoded.subject == "user-123"
    assert decoded.jti == created.jti
    assert decoded.token_type == "access"


def test_jwt_rejects_wrong_token_type(test_settings: Settings) -> None:
    token, _ = create_token(
        subject="user-123", token_type="refresh", settings=test_settings
    )
    with pytest.raises(ValueError, match="token type"):
        decode_token(token, expected_type="access", settings=test_settings)


def test_jwt_rejects_expired_token(test_settings: Settings) -> None:
    token, _ = create_token(
        subject="user-123",
        token_type="access",
        settings=test_settings,
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(ValueError, match="Invalid or expired"):
        decode_token(token, expected_type="access", settings=test_settings)


def test_jwt_revocation(test_settings: Settings) -> None:
    token_revocation_store.clear()
    token, payload = create_token(
        subject="user-123", token_type="access", settings=test_settings
    )
    token_revocation_store.revoke(payload.jti, payload.expires_at)
    with pytest.raises(ValueError, match="revoked"):
        decode_token(token, expected_type="access", settings=test_settings)
    token_revocation_store.clear()


def test_sliding_window_rate_limiter() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.check("ip:1") is None
    assert limiter.check("ip:1") is None
    retry_after = limiter.check("ip:1")
    assert retry_after is not None and retry_after >= 1
    assert limiter.check("ip:2") is None
