"""Tests for FastAPI application startup and health endpoint."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app, create_app


def test_app_startup_and_routes() -> None:
    assert "/health" in app.openapi()["paths"]


def test_health_endpoint(test_app) -> None:
    with TestClient(test_app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "twiggy-genie",
    }


def test_cors_allows_configured_origin_and_blocks_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173,https://app.example.com")
    get_settings.cache_clear()
    try:
        cors_app = create_app()
        with TestClient(cors_app) as client:
            allowed = client.options(
                "/health",
                headers={
                    "Origin": "https://app.example.com",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Authorization",
                },
            )
            assert allowed.status_code == 200
            assert allowed.headers.get("access-control-allow-origin") == "https://app.example.com"
            assert allowed.headers.get("access-control-allow-credentials") == "true"

            denied = client.options(
                "/health",
                headers={
                    "Origin": "https://evil.example.net",
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert denied.headers.get("access-control-allow-origin") is None

            health = client.get("/health", headers={"Origin": "http://localhost:5173"})
            assert health.status_code == 200
            assert health.headers.get("access-control-allow-origin") == "http://localhost:5173"
    finally:
        get_settings.cache_clear()


def test_cors_rejects_wildcard_and_restricts_production_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "*")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="wildcard|'*'"):
            get_settings().get_cors_origins()
    finally:
        get_settings.cache_clear()

    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "p" * 40)
    get_settings.cache_clear()
    try:
        assert get_settings().get_cors_origins() == []
    finally:
        get_settings.cache_clear()
