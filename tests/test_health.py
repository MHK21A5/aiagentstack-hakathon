"""Tests for FastAPI application startup and health endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import HealthResponse, app

EXPECTED_HEALTH_PAYLOAD = {
    "status": "healthy",
    "service": "agentshield-api",
    "api_version": "v1",
}


def test_app_import_and_metadata() -> None:
    assert app is not None
    assert app.title == "AgentShield API"
    assert app.description == "Security Gateway for Autonomous AI Agents"
    assert app.version == "1.0.0"


def test_root_endpoint_returns_200() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "agentshield-api"
    assert body["title"] == "AgentShield API"
    assert body["version"] == "1.0.0"
    assert body["api_version"] == "v1"


def test_health_endpoint_returns_200_and_expected_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload == EXPECTED_HEALTH_PAYLOAD
    validated = HealthResponse.model_validate(payload)
    assert validated.status == "healthy"


def test_v1_health_endpoint_returns_200_and_expected_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload == EXPECTED_HEALTH_PAYLOAD
    validated = HealthResponse.model_validate(payload)
    assert validated.api_version == "v1"
