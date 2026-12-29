"""API tests for registration, login, refresh, logout, profile, and rate limiting."""

from __future__ import annotations

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def _register_user(
    client: TestClient,
    *,
    email: str = "alice@example.com",
    full_name: str = "Alice Engineer",
    password: str = "SecurePass99",
) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": full_name, "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_register_and_get_me(client: TestClient) -> None:
    data = _register_user(client, email="  Alice@Example.COM ")
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "alice@example.com"
    assert "password_hash" not in data["user"]

    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@example.com"
    assert me_resp.headers["x-content-type-options"] == "nosniff"
    assert me_resp.headers["x-frame-options"] == "DENY"


def test_register_duplicate_email_returns_409(client: TestClient) -> None:
    _register_user(client, email="dup@example.com")
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "DUP@example.com",
            "full_name": "Duplicate User",
            "password": "AnotherPass99",
        },
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "email_already_registered"


def test_register_weak_password_returns_422(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@example.com",
            "full_name": "Weak Pass",
            "password": "onlyletters",
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_login_success_and_wrong_password(client: TestClient) -> None:
    _register_user(client, email="bob@example.com", password="CorrectHorse99")

    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword1"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["error"]["code"] == "invalid_credentials"

    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword1"},
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "invalid_credentials"

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "CorrectHorse99"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == "bob@example.com"


def test_protected_endpoint_requires_bearer_token(client: TestClient) -> None:
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "authentication_required"


def test_refresh_rotates_token_and_logout_revokes_access(client: TestClient) -> None:
    registered = _register_user(client, email="carol@example.com")
    old_refresh = registered["refresh_token"]

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200
    new_access = refreshed.json()["access_token"]
    new_refresh = refreshed.json()["refresh_token"]

    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert reused.status_code == 401

    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_access}"},
        json={"refresh_token": new_refresh},
    )
    assert logout_resp.status_code == 200

    me_after = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert me_after.status_code == 401


def test_update_user_settings(client: TestClient) -> None:
    registered = _register_user(client, email="dan@example.com")
    resp = client.patch(
        "/api/v1/auth/me/settings",
        headers={"Authorization": f"Bearer {registered['access_token']}"},
        json={"theme": "light", "default_top_k": 8, "default_retrieval_strategy": "dense"},
    )
    assert resp.status_code == 200
    settings_json = resp.json()["settings_json"]
    assert settings_json["theme"] == "light"
    assert settings_json["default_top_k"] == 8
    assert settings_json["default_retrieval_strategy"] == "dense"


def test_login_rate_limiting(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(
        environment="testing",
        jwt_secret_key="rate-limit-test-secret-with-enough-chars-12345",
        database_url="sqlite:///:memory:",
        auth_rate_limit_max_attempts=2,
        auth_rate_limit_window_seconds=60,
    )
    app = create_app(settings=settings, engine=sqlite_engine)
    with TestClient(app) as limited_client:
        for _ in range(2):
            r = limited_client.post(
                "/api/v1/auth/login",
                json={"email": "x@example.com", "password": "Password1"},
            )
            assert r.status_code == 401
        blocked = limited_client.post(
            "/api/v1/auth/login",
            json={"email": "x@example.com", "password": "Password1"},
        )
        assert blocked.status_code == 429
        assert "retry-after" in blocked.headers
