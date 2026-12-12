"""Tests for GET /api/v1/cluster/deployment with mocked Gateway MCP."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import cluster as cluster_module
from app.main import app


@pytest.fixture(autouse=True)
def clear_cluster_cache() -> None:
    cluster_module._deployment_cache.clear()
    yield
    cluster_module._deployment_cache.clear()


def test_get_cluster_deployment_returns_gateway_json_unchanged(monkeypatch) -> None:
    sample_gateway_payload = {
        "decision": "ALLOW",
        "reason_code": "OK",
        "namespace": "demo",
        "deployment": "demo-app",
        "desired_replicas": 1,
        "ready_replicas": 1,
        "available_replicas": 1,
        "image": "nginx:1.27-alpine",
        "rollout_complete": True,
        "pods": [
            {
                "name": "demo-app-abc123",
                "phase": "Running",
                "restarts": 0,
            }
        ],
    }
    calls = 0

    async def fake_fetch(gateway_url: str) -> dict:
        nonlocal calls
        calls += 1
        assert gateway_url == "http://127.0.0.1:9000/mcp"
        return sample_gateway_payload

    monkeypatch.delenv("GATEWAY_URL", raising=False)
    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", fake_fetch)

    with TestClient(app) as client:
        response = client.get("/api/v1/cluster/deployment")
        cached_response = client.get("/api/v1/cluster/deployment")

    assert response.status_code == 200
    assert response.json() == sample_gateway_payload
    assert cached_response.status_code == 200
    assert cached_response.json() == sample_gateway_payload
    assert calls == 1


def test_get_cluster_deployment_returns_502_error_response_when_unreachable(
    monkeypatch,
) -> None:
    async def failing_fetch(gateway_url: str) -> dict:
        assert gateway_url == "http://gateway.test:9000/mcp"
        raise ConnectionError("Connection refused")

    monkeypatch.setenv("GATEWAY_URL", "http://gateway.test:9000/mcp")
    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", failing_fetch)

    with TestClient(app) as client:
        response = client.get("/api/v1/cluster/deployment")

    assert response.status_code == 502
    body = response.json()
    assert body["api_version"] == "v1"
    assert body["error"]["code"] == "EXECUTION_FAILED"
    assert "Gateway MCP unreachable" in body["error"]["message"]
    assert body["error"]["details"] == {"gateway_url": "http://gateway.test:9000/mcp"}
    assert "timestamp" in body
