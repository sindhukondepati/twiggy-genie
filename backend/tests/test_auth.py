"""Positive, negative, and JWT security tests for authentication endpoints."""

from __future__ import annotations

import base64
import json
from datetime import timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, verify_password
from app.models import User


def _signup(client: TestClient, email: str = "alice@example.com", password: str = "StrongPass123!", full_name: str = "Alice Doe"):
    return client.post(
        "/auth/signup",
        json={"email": email, "password": password, "full_name": full_name},
    )


def test_signup_creates_hashed_password_and_returns_token(test_app, db_session: Session) -> None:
    with TestClient(test_app) as client:
        response = _signup(client, email="  Alice@Example.COM ", full_name="  Alice Doe  ")

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert isinstance(body["access_token"], str) and body["access_token"]
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["full_name"] == "Alice Doe"
    assert body["user"]["is_active"] is True
    assert "hashed_password" not in body["user"]
    assert "password" not in body["user"]

    stored = db_session.scalar(select(User).where(User.email == "alice@example.com"))
    assert stored is not None
    assert stored.hashed_password != "StrongPass123!"
    assert stored.hashed_password.startswith("$argon2id$")
    assert verify_password("StrongPass123!", stored.hashed_password)
    assert not verify_password("WrongPass123!", stored.hashed_password)


def test_signup_duplicate_email_case_insensitive_returns_409(test_app) -> None:
    with TestClient(test_app) as client:
        first = _signup(client, email="bob@example.com")
        second = _signup(client, email="BOB@example.com")

    assert first.status_code == 201
    assert second.status_code == 409


def test_signup_validation_errors(test_app) -> None:
    with TestClient(test_app) as client:
        # Invalid email
        assert _signup(client, email="not-an-email").status_code == 422
        # Too short password
        assert _signup(client, email="u1@example.com", password="short").status_code == 422
        # Blank password
        assert _signup(client, email="u2@example.com", password="        ").status_code == 422
        # Blank full name
        assert _signup(client, email="u3@example.com", full_name="   ").status_code == 422
        # Extra forbidden field (mass-assignment protection)
        res = client.post(
            "/auth/signup",
            json={
                "email": "u4@example.com",
                "password": "StrongPass123!",
                "full_name": "User Four",
                "is_active": False,
            },
        )
        assert res.status_code == 422


def test_login_positive_and_negative(test_app, db_session: Session) -> None:
    with TestClient(test_app) as client:
        signup_res = _signup(client, email="carol@example.com", password="CorrectPassword9!")
        assert signup_res.status_code == 201

        # Positive login with uppercase email
        ok = client.post(
            "/auth/login",
            json={"email": "CAROL@example.com", "password": "CorrectPassword9!"},
        )
        assert ok.status_code == 200
        assert ok.json()["token_type"] == "bearer"
        assert ok.json()["user"]["email"] == "carol@example.com"

        # Wrong password
        bad_pw = client.post(
            "/auth/login",
            json={"email": "carol@example.com", "password": "WrongPassword!"},
        )
        # Unknown email
        unknown = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "CorrectPassword9!"},
        )
        assert bad_pw.status_code == 401
        assert unknown.status_code == 401
        assert bad_pw.json()["detail"] == unknown.json()["detail"]

        # Inactive user cannot log in
        carol = db_session.scalar(select(User).where(User.email == "carol@example.com"))
        assert carol is not None
        carol.is_active = False
        db_session.commit()

        inactive = client.post(
            "/auth/login",
            json={"email": "carol@example.com", "password": "CorrectPassword9!"},
        )
        assert inactive.status_code == 401


def test_me_endpoint_valid_and_invalid_tokens(test_app, db_session: Session) -> None:
    settings = get_settings()

    with TestClient(test_app) as client:
        signup_res = _signup(client, email="dave@example.com")
        assert signup_res.status_code == 201
        token = signup_res.json()["access_token"]
        user_id = signup_res.json()["user"]["id"]

        # Valid token
        me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["id"] == user_id
        assert me.json()["email"] == "dave@example.com"
        assert "hashed_password" not in me.json()

        # Missing Authorization header
        assert client.get("/auth/me").status_code == 401
        # Wrong scheme
        assert client.get("/auth/me", headers={"Authorization": f"Basic {token}"}).status_code == 401
        # Malformed token
        assert client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401

        # Expired token
        expired_token, _ = create_access_token(
            subject=user_id,
            expires_delta=timedelta(seconds=-10),
        )
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code == 401

        # Signed with wrong secret
        wrong_secret_token = jwt.encode(
            {"sub": user_id, "type": "access", "iat": 1_700_000_000, "exp": 2_000_000_000},
            "completely-wrong-secret-key-for-hs256-tests",
            algorithm=settings.jwt_algorithm,
        )
        assert (
            client.get("/auth/me", headers={"Authorization": f"Bearer {wrong_secret_token}"}).status_code
            == 401
        )

        # Unsigned alg:none token forgery attempt
        header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=")
        body = base64.urlsafe_b64encode(
            json.dumps({"sub": user_id, "type": "access", "iat": 1_700_000_000, "exp": 2_000_000_000}).encode()
        ).rstrip(b"=")
        none_token = f"{header.decode()}.{body.decode()}."
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {none_token}"}).status_code == 401

        # Wrong token type
        wrong_type_token = jwt.encode(
            {"sub": user_id, "type": "refresh", "iat": 1_700_000_000, "exp": 2_000_000_000},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        assert (
            client.get("/auth/me", headers={"Authorization": f"Bearer {wrong_type_token}"}).status_code
            == 401
        )

        # Deactivated user token must be rejected
        dave = db_session.get(User, user_id)
        assert dave is not None
        dave.is_active = False
        db_session.commit()
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_production_jwt_secret_validation_and_no_secret_leakage(monkeypatch) -> None:
    import pytest

    from app.core.config import Settings
    from app.core.security import decode_access_token
    from app.main import create_app

    # 1. Missing / empty / whitespace secret rejected in production startup.
    for bad_empty in ("", "   "):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("JWT_SECRET_KEY", bad_empty)
        get_settings.cache_clear()
        try:
            with pytest.raises(ValueError, match="must not be empty"):
                create_app()
        finally:
            get_settings.cache_clear()

    # 2. Known placeholder secrets rejected in production without leaking values.
    for placeholder in (
        "replace-with-a-strong-random-secret-key",
        "replace-with-a-strong-random-secret",
        "change-me",
        "REPLACE-WITH-MY-CUSTOM-PLACEHOLDER-1234567890",
    ):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("JWT_SECRET_KEY", placeholder)
        get_settings.cache_clear()
        try:
            with pytest.raises(ValueError, match="placeholder") as exc_info:
                create_app()
            assert placeholder not in str(exc_info.value)
        finally:
            get_settings.cache_clear()

    # 3. Short secret (< 32 UTF-8 bytes) rejected in production without leaking value.
    short_canary = "tiny-leaky-canary-999"
    for short_secret in (short_canary, "x" * 31):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("JWT_SECRET_KEY", short_secret)
        get_settings.cache_clear()
        try:
            with pytest.raises(ValueError, match="at least 32 bytes") as exc_info:
                create_app()
            assert short_secret not in str(exc_info.value)
        finally:
            get_settings.cache_clear()

    # 4. Valid strong (>= 32 bytes) production secret succeeds at startup & signs/verifies tokens.
    strong_secret = "k9_prod_test_key_with_sufficient_length_0123456789"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", strong_secret)
    get_settings.cache_clear()
    try:
        prod_app = create_app()
        assert prod_app is not None
        token, expires_in = create_access_token("prod-user-1")
        assert expires_in > 0
        assert decode_access_token(token)["sub"] == "prod-user-1"
    finally:
        get_settings.cache_clear()

    # 5. Explicitly configured dev/test secret continues working cleanly.
    dev_settings = Settings(app_env="development", jwt_secret_key="explicit-dev-test-secret")
    assert dev_settings.validate_jwt_secret() == "explicit-dev-test-secret"
    test_settings = Settings(app_env="test", jwt_secret_key="explicit-test-secret")
    assert test_settings.validate_jwt_secret() == "explicit-test-secret"
