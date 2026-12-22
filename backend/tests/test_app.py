"""Tests for FastAPI application startup and health endpoint."""

from fastapi.testclient import TestClient

from app.main import app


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
