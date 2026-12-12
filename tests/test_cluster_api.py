"""Tests for GET /api/v1/cluster/deployment with mocked Gateway MCP."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import cluster as cluster_module
from app.main import app
from tests.conftest import get_test_admin_headers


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

    async def fake_fetch(gateway_url: str, _secret: str, contract_id: str) -> dict:
        nonlocal calls
        calls += 1
        assert gateway_url == "http://gateway:9001"
        assert contract_id
        return sample_gateway_payload

    monkeypatch.setenv("GATEWAY_INTERNAL_URL", "http://gateway:9001")
    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", fake_fetch)

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        response = client.get("/api/v1/cluster/deployment", headers=headers)
        cached_response = client.get("/api/v1/cluster/deployment", headers=headers)

    assert response.status_code == 200
    assert response.json() == sample_gateway_payload
    assert cached_response.status_code == 200
    assert cached_response.json() == sample_gateway_payload
    assert calls == 1


def test_get_cluster_deployment_returns_denial_state_when_gateway_denies(
    monkeypatch,
) -> None:
    async def denied_fetch(gateway_url: str, _secret: str, contract_id: str) -> dict:
        assert gateway_url == "http://gateway.test:9001"
        assert contract_id
        return cluster_module._denied("GATEWAY_UNAVAILABLE")

    monkeypatch.setenv("GATEWAY_INTERNAL_URL", "http://gateway.test:9001")
    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", denied_fetch)

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        response = client.get("/api/v1/cluster/deployment", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "BLOCK"
    assert body["reason_code"] == "GATEWAY_UNAVAILABLE"
    assert body["desired_replicas"] is None
