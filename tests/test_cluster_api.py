"""Monitor-backed cluster status, authorization, cache, and redaction tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import cluster as cluster_module
from app.main import app
from app.schemas.v1.audit import AuditEventType
from tests.conftest import get_test_admin_headers


@pytest.fixture(autouse=True)
def clear_cluster_cache() -> None:
    cluster_module._deployment_cache.clear()
    yield
    cluster_module._deployment_cache.clear()


def _register_and_login(
    client: TestClient,
    username: str,
    password: str = "StrongPassword123!",
) -> tuple[dict[str, str], dict]:
    reg = client.post("/api/v1/auth/register", json={"username": username, "password": password})
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    body = login.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def _login_headers(client: TestClient, username: str, password: str = "StrongPassword123!") -> dict[str, str]:
    login = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_get_cluster_deployment_returns_gateway_json_unchanged_for_authorized_roles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Authorized roles (ADMIN, APPROVER, AUDITOR) receive the exact ClusterDeploymentStatus payload."""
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
        admin_h = get_test_admin_headers(client)
        _, approver_u = _register_and_login(client, "cluster-approver")
        _, auditor_u = _register_and_login(client, "cluster-auditor")
        assert (
            client.patch(
                f"/api/v1/admin/users/{approver_u['user_id']}/role",
                json={"role": "APPROVER"},
                headers=admin_h,
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/admin/users/{auditor_u['user_id']}/role",
                json={"role": "AUDITOR"},
                headers=admin_h,
            ).status_code
            == 200
        )
        approver_h = _login_headers(client, "cluster-approver")
        auditor_h = _login_headers(client, "cluster-auditor")

        response = client.get("/api/v1/cluster/deployment", headers=admin_h)
        cached_response = client.get("/api/v1/cluster/deployment", headers=approver_h)
        auditor_response = client.get("/api/v1/cluster/deployment", headers=auditor_h)

    assert response.status_code == 200
    assert response.json()["decision"] == "ALLOW"
    assert response.json()["desired_replicas"] == sample_gateway_payload["desired_replicas"]
    assert cached_response.status_code == 200
    assert cached_response.json() == response.json()
    assert auditor_response.status_code == 200
    assert auditor_response.json() == response.json()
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


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda: ConnectionError("Connection refused to http://10.0.0.55:9000/mcp token=secret123"),
        lambda: TimeoutError("Timed out talking to 192.168.10.20:9000"),
        lambda: RuntimeError("Internal traceback /var/run/secrets/kubernetes.io"),
    ],
)
def test_get_cluster_deployment_returns_safe_denial_without_raw_gateway_exception(
    monkeypatch: pytest.MonkeyPatch,
    exc_factory,
) -> None:
    """Gateway failures return a denial without exposing URL or exception details."""
    async def failing_fetch(gateway_url: str, _secret: str, contract_id: str) -> dict:
        assert gateway_url == "http://user:topsecret@10.9.8.7:9000/mcp"
        assert contract_id
        raise exc_factory()

    monkeypatch.setenv("GATEWAY_INTERNAL_URL", "http://user:topsecret@10.9.8.7:9000/mcp")
    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", failing_fetch)

    with TestClient(app) as client:
        admin_h = get_test_admin_headers(client)
        response = client.get("/api/v1/cluster/deployment", headers=admin_h)

        assert response.status_code == 200
        raw_text = response.text
        assert "10.9.8.7" not in raw_text
        assert "topsecret" not in raw_text
        assert "10.0.0.55" not in raw_text
        assert "192.168.10.20" not in raw_text
        assert "secret123" not in raw_text
        assert "/var/run/secrets" not in raw_text

        body = response.json()
        assert body["decision"] == "BLOCK"
        assert body["reason_code"] == "GATEWAY_UNAVAILABLE"

        logs = client.get("/api/v1/audit-logs", headers=admin_h).json()["items"]
        fail_events = [
            e
            for e in logs
            if e["event_type"] == AuditEventType.EXECUTION_FAILED.value
            and (e.get("metadata") or {}).get("resource") == "GET /api/v1/cluster/deployment"
        ]
        assert len(fail_events) == 1
        serialized_audit = str(fail_events[0])
        assert "10.9.8.7" not in serialized_audit
        assert "topsecret" not in serialized_audit


def test_cluster_deployment_rejects_unauthenticated_and_audits_attempt() -> None:
    """Unauthenticated request returns 401 and writes a single AUTHORIZATION_DENIED audit event."""
    with TestClient(app) as client:
        unauth = client.get("/api/v1/cluster/deployment")
        assert unauth.status_code == 401

        bad_tok = client.get(
            "/api/v1/cluster/deployment",
            headers={"Authorization": "Bearer not-a-real-jwt"},
        )
        assert bad_tok.status_code == 401

        admin_h = get_test_admin_headers(client)
        logs = client.get("/api/v1/audit-logs", headers=admin_h).json()["items"]
        denied = [
            e
            for e in logs
            if e["event_type"] == AuditEventType.AUTHORIZATION_DENIED.value
            and (e.get("metadata") or {}).get("resource") == "GET /api/v1/cluster/deployment"
        ]
        assert len(denied) == 2
        assert "not-a-real-jwt" not in str(denied)


def test_cluster_deployment_denies_agent_role_with_403_and_audits() -> None:
    """Self-registered AGENT accounts cannot access /api/v1/cluster/deployment (403 + single audit)."""
    with TestClient(app) as client:
        agent_h, _ = _register_and_login(client, "cluster-blocked-agent")
        resp = client.get("/api/v1/cluster/deployment", headers=agent_h)
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN"

        admin_h = get_test_admin_headers(client)
        logs = client.get("/api/v1/audit-logs", headers=admin_h).json()["items"]
        denied = [
            e
            for e in logs
            if e["event_type"] == AuditEventType.AUTHORIZATION_DENIED.value
            and e["requested_by"] == "cluster-blocked-agent"
            and (e.get("metadata") or {}).get("resource") == "GET /api/v1/cluster/deployment"
        ]
        assert len(denied) == 1


def test_cluster_deployment_rejects_disabled_user_and_stale_jwt(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Disabled accounts and stale JWTs from pre-role-change tokens return 401."""
    async def fake_fetch(_gateway_url: str, _secret: str, _contract_id: str) -> dict:
        return {"decision": "ALLOW", "reason_code": "OK", "pods": []}

    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", fake_fetch)

    with TestClient(app) as client:
        admin_h = get_test_admin_headers(client)
        _, approver_u = _register_and_login(client, "cluster-stale-user")
        assert (
            client.patch(
                f"/api/v1/admin/users/{approver_u['user_id']}/role",
                json={"role": "APPROVER"},
                headers=admin_h,
            ).status_code
            == 200
        )
        approver_h = _login_headers(client, "cluster-stale-user")
        assert client.get("/api/v1/cluster/deployment", headers=approver_h).status_code == 200

        # Role downgrade -> old APPROVER token must immediately be rejected with 401
        assert (
            client.patch(
                f"/api/v1/admin/users/{approver_u['user_id']}/role",
                json={"role": "AGENT"},
                headers=admin_h,
            ).status_code
            == 200
        )
        assert client.get("/api/v1/cluster/deployment", headers=approver_h).status_code == 401

        # Re-promote & re-login, then disable account in DB -> token rejected with 401
        assert (
            client.patch(
                f"/api/v1/admin/users/{approver_u['user_id']}/role",
                json={"role": "AUDITOR"},
                headers=admin_h,
            ).status_code
            == 200
        )
        auditor_h = _login_headers(client, "cluster-stale-user")
        assert client.get("/api/v1/cluster/deployment", headers=auditor_h).status_code == 200

        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute(
                    "UPDATE users SET is_active = 0 WHERE user_id = ?",
                    (approver_u["user_id"],),
                )
        finally:
            conn.close()

        assert client.get("/api/v1/cluster/deployment", headers=auditor_h).status_code == 401
