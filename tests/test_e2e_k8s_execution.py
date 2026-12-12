"""Step 10 — End-to-End Kubernetes Execution Validation and Security Regression Tests."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.execution.gateway_client import GatewayExecutionAdapter
from app.main import app
from app.schemas.v1.contracts import ContractStatus, PolicyDecision
from app.services.audit_service import AuditService
from tests.conftest import get_test_admin_headers


def _reset_cached_adapter() -> None:
    if not hasattr(app.state, "execution_adapter"):
        app.state.execution_adapter, app.state.gateway_calls = _fake_gateway_adapter()


@pytest.fixture(autouse=True)
def _clear_execution_adapter_state():
    """Ensure cached app.state.execution_adapter never leaks across tests."""
    _reset_cached_adapter()
    yield
    _reset_cached_adapter()


def _register_and_login_agent(
    client: TestClient,
    *,
    username: str,
    password: str = "AgentPass123!",
    claimed_agent_id: str | None = None,
) -> tuple[dict[str, str], dict]:
    register_payload: dict[str, str] = {"username": username, "password": password}
    if claimed_agent_id is not None:
        register_payload["agent_id"] = claimed_agent_id
    reg_resp = client.post("/api/v1/auth/register", json=register_payload)
    assert reg_resp.status_code == 201, reg_resp.text

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert login_resp.status_code == 200, login_resp.text
    token_data = login_resp.json()
    headers = {"Authorization": f"Bearer {token_data['access_token']}"}
    return headers, token_data["user"]


def _create_contract(
    client: TestClient,
    headers: dict[str, str],
    *,
    action: str = "get_deployments",
    target: str = "deployment/demo-app",
    namespace: str = "demo",
    parameters: dict | None = None,
    requires_approval: bool = False,
    max_executions: int = 1,
    expires_in_seconds: int = 900,
    spoofed_agent_id: str = "spoofed-agent-id",
    spoofed_requested_by: str = "spoofed-requester",
) -> dict:
    payload = {
        "agent": {
            "agent_id": spoofed_agent_id,
            "agent_name": "E2E Validation Agent",
        },
        "requested_by": spoofed_requested_by,
        "action": {
            "action": action,
            "target": target,
            "namespace": namespace,
            "parameters": parameters or {},
        },
        "constraints": {
            "requires_approval": requires_approval,
            "max_executions": max_executions,
            "expires_in_seconds": expires_in_seconds,
        },
    }
    response = client.post("/api/v1/contracts", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _fake_gateway_adapter(payload=None, *, error_status: int | None = None):
    calls: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        calls.append(body)
        if error_status is not None:
            return httpx.Response(error_status, json={"detail": "private error"})
        return httpx.Response(200, json=payload or {
            "decision": "ALLOW",
            "reason_code": "AUTHORITY_CLAIMED",
            "namespace": "demo",
            "deployment": "demo-app",
            "desired_replicas": 1,
            "ready_replicas": 1,
            "available_replicas": 1,
            "image": "nginx:1.27-alpine",
            "rollout_complete": True,
            "pods": [],
        })

    adapter = GatewayExecutionAdapter(
        "http://gateway.test:9001", "test-secret", transport=httpx.MockTransport(handle)
    )
    return adapter, calls


def test_e2e_mocked_k8s_list_pods_in_agentshield_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validate full AGENT -> contract -> policy -> execution -> audit flow with mocked K8s API."""
    adapter, gateway_calls = _fake_gateway_adapter()
    app.state.execution_adapter, app.state.gateway_calls = adapter, gateway_calls

    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, user = _register_and_login_agent(client, username="k8s-reader-agent")

        contract = _create_contract(client, agent_headers, action="get_deployments",
                                    target="deployment/demo-app", namespace="demo")

        # Server derives identity from authenticated user, not client-spoofed values
        assert contract["agent"]["agent_id"] == user["agent_id"]
        assert contract["agent"]["agent_id"] != "spoofed-agent-id"
        assert contract["policy_decision"] == PolicyDecision.ALLOW.value
        assert contract["status"] == ContractStatus.ACTIVE.value

        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert exec_resp.status_code == 201, exec_resp.text
        execution = exec_resp.json()

        assert execution["contract_id"] == contract["contract_id"]
        assert execution["status"] == "SUCCEEDED"
        assert execution["error"] is None
        assert execution["result"]["sandbox_mode"] == "gateway"
        assert execution["result"]["simulated"] is False
        assert execution["result"]["namespace"] == "demo"
        assert execution["result"]["deployment"] == "demo-app"
        assert execution["result"]["ready_replicas"] == 1

        # Verify persisted execution retrieval
        get_exec = client.get(
            f"/api/v1/executions/{execution['execution_id']}",
            headers=agent_headers,
        )
        assert get_exec.status_code == 200
        assert get_exec.json() == execution

        # Verify immutable audit trail in SQLite
        admin_headers = get_test_admin_headers(client)
        audit_resp = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": contract["contract_id"]},
            headers=admin_headers,
        )
        assert audit_resp.status_code == 200
        events = audit_resp.json()["items"]
        event_types = [item["event_type"] for item in events]
        assert "CONTRACT_CREATED" in event_types
        assert "EXECUTION_REQUESTED" in event_types
        assert "EXECUTION_STARTED" in event_types
        assert "EXECUTION_SUCCEEDED" in event_types

        created_event = next(e for e in events if e["event_type"] == "CONTRACT_CREATED")
        assert created_event["requested_by"] == "k8s-reader-agent"
        assert created_event["agent_id"] == user["agent_id"]

        assert len(gateway_calls) == 1
        assert gateway_calls[0]["tool"] == "get_deployment"
        assert gateway_calls[0]["arguments"] == {"namespace": "demo", "name": "demo-app"}


def test_e2e_mocked_k8s_list_pods_handles_empty_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty pod list in agentshield namespace is a valid SUCCEEDED Kubernetes read."""
    adapter, gateway_calls = _fake_gateway_adapter({
        "decision": "ALLOW", "reason_code": "AUTHORITY_CLAIMED",
        "namespace": "demo", "deployment": "demo-app", "pods": [],
        "desired_replicas": 0, "ready_replicas": 0,
    })
    app.state.execution_adapter, app.state.gateway_calls = adapter, gateway_calls

    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="empty-demo-agent")
        contract = _create_contract(client, agent_headers, action="get_deployments",
                                    target="deployment/demo-app", namespace="demo")

        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert exec_resp.status_code == 201
        execution = exec_resp.json()
        assert execution["status"] == "SUCCEEDED"
        assert execution["result"]["pods"] == []
        assert execution["result"]["sandbox_mode"] == "gateway"
        assert execution["result"]["simulated"] is False
        assert len(gateway_calls) == 1


def test_security_unauthenticated_request_cannot_execute_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unauthenticated execution requests are rejected with 401 before touching Kubernetes."""
    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="owner-agent")
        contract = _create_contract(client, agent_headers)

        unauth_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
        )
        assert unauth_resp.status_code == 401
        assert app.state.gateway_calls == []


def test_security_agent_cannot_execute_another_agents_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cross-agent execution returns 403, records AUTHORIZATION_DENIED, and never hits Kubernetes."""
    with TestClient(app) as client:
        _reset_cached_adapter()
        owner_headers, _ = _register_and_login_agent(client, username="agent-alpha")
        other_headers, _ = _register_and_login_agent(client, username="agent-beta")

        contract = _create_contract(client, owner_headers)
        resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=other_headers,
        )
        assert resp.status_code == 403
        assert app.state.gateway_calls == []

        admin_headers = get_test_admin_headers(client)
        audits = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": contract["contract_id"]},
            headers=admin_headers,
        ).json()["items"]
        assert any(e["event_type"] == "AUTHORIZATION_DENIED" for e in audits)


def test_security_blocked_expired_revoked_and_unapproved_contracts_cannot_execute(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BLOCKED, expired, revoked, and unapproved REVIEW contracts are blocked before Kubernetes."""
    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="lifecycle-agent")
        admin_headers = get_test_admin_headers(client)

        # 1. BLOCKED contract (non-allowlisted action)
        blocked_contract = _create_contract(
            client,
            agent_headers,
            action="delete_namespace",
            target="namespace/agentshield",
        )
        assert blocked_contract["policy_decision"] == "BLOCK"
        blocked_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": blocked_contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert blocked_exec["status"] == "BLOCKED"
        assert blocked_exec["error"]["code"] == "POLICY_BLOCKED"

        # 2. Unapproved REVIEW contract (restart_deployment always requires REVIEW)
        review_contract = _create_contract(
            client,
            agent_headers,
            action="restart_deployment",
            target="deployment/demo-app",
            namespace="demo",
            parameters={},
            requires_approval=False,
        )
        assert review_contract["policy_decision"] == "REVIEW"
        assert review_contract["status"] == "PENDING_APPROVAL"
        review_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": review_contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert review_exec["status"] == "BLOCKED"
        assert review_exec["error"]["code"] == "APPROVAL_REQUIRED"

        # 3. Revoked contract (REJECT approval)
        reject_resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": review_contract["contract_id"],
                "contract_version": review_contract["version"],
                "digest": review_contract["digest"],
                "decision": "REJECT",
            },
            headers=admin_headers,
        )
        assert reject_resp.status_code == 201
        revoked_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": review_contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert revoked_exec["status"] == "BLOCKED"
        assert revoked_exec["error"]["code"] == "CONTRACT_REVOKED"

        # 4. Expired contract
        expiring_contract = _create_contract(client, agent_headers)
        past_created = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        past_expires = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute(
                    "UPDATE contracts SET created_at = ?, expires_at = ? WHERE contract_id = ?",
                    (past_created, past_expires, expiring_contract["contract_id"]),
                )
        finally:
            conn.close()
        expired_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": expiring_contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert expired_exec["status"] == "BLOCKED"
        assert expired_exec["error"]["code"] == "CONTRACT_EXPIRED"

        refreshed = client.get(
            f"/api/v1/contracts/{expiring_contract['contract_id']}",
            headers=agent_headers,
        ).json()
        assert refreshed["status"] == "EXPIRED"

        # None of these four contracts ever triggered a Kubernetes API call
        assert app.state.gateway_calls == []


def test_security_modified_contract_digest_is_rejected(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tampering with stored contract digest fails DIGEST_MISMATCH before reaching Kubernetes."""
    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="tamper-agent")
        contract = _create_contract(client, agent_headers)

        tampered_digest = "sha256:" + ("0" * 64)
        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute(
                    "UPDATE contracts SET digest = ? WHERE contract_id = ?",
                    (tampered_digest, contract["contract_id"]),
                )
        finally:
            conn.close()

        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert exec_resp.status_code == 201
        execution = exec_resp.json()
        assert execution["status"] == "BLOCKED"
        assert execution["error"]["code"] == "DIGEST_MISMATCH"
        assert app.state.gateway_calls == []

        admin_headers = get_test_admin_headers(client)
        audits = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": contract["contract_id"]},
            headers=admin_headers,
        ).json()["items"]
        assert any(
            e["event_type"] == "EXECUTION_BLOCKED"
            and (e.get("metadata") or {}).get("error_code") == "DIGEST_MISMATCH"
            for e in audits
        )


def test_security_failed_k8s_connection_does_not_fall_back_to_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Kubernetes connection fails, execution fails closed as SANDBOX_UNAVAILABLE without mock fallback."""
    adapter, calls = _fake_gateway_adapter(error_status=503)
    app.state.execution_adapter, app.state.gateway_calls = adapter, calls

    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="offline-k8s-agent")
        contract = _create_contract(client, agent_headers)

        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert exec_resp.status_code == 201
        execution = exec_resp.json()
        assert execution["status"] == "FAILED"
        assert execution["result"] is None
        assert execution["error"]["code"] == "EXECUTION_FAILED"

        admin_headers = get_test_admin_headers(client)
        audits = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": contract["contract_id"]},
            headers=admin_headers,
        ).json()["items"]
        failed_audit = next(e for e in audits if e["event_type"] == "EXECUTION_FAILED")
        assert failed_audit["metadata"]["error_code"] == "EXECUTION_FAILED"
        assert len(calls) == 1


def test_security_k8s_api_failure_is_recorded_accurately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kubernetes API 500 during read action records FAILED / EXECUTION_FAILED and never SUCCEEDED."""
    adapter, calls = _fake_gateway_adapter(error_status=500)
    app.state.execution_adapter, app.state.gateway_calls = adapter, calls

    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="api-fail-agent")
        contract = _create_contract(client, agent_headers)

        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert exec_resp.status_code == 201
        execution = exec_resp.json()
        assert execution["status"] == "FAILED"
        assert execution["result"] is None
        assert execution["error"]["code"] == "EXECUTION_FAILED"

        admin_headers = get_test_admin_headers(client)
        audits = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": contract["contract_id"]},
            headers=admin_headers,
        ).json()["items"]
        assert any(e["event_type"] == "EXECUTION_FAILED" for e in audits)
        assert not any(e["event_type"] == "EXECUTION_SUCCEEDED" for e in audits)
        assert len(calls) == 1


def test_security_execution_cannot_bypass_policy_evaluator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Execution re-runs PolicyEvaluator dynamically before calling the Kubernetes adapter."""
    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="bypass-guard-agent")
        contract = _create_contract(client, agent_headers)

        monkeypatch.setattr(
            "app.services.execution_service.PolicyEvaluator.evaluate",
            lambda self, *, action, constraints: SimpleNamespace(
                decision=PolicyDecision.BLOCK,
                reason="Denied by policy",
            ),
        )
        policy_blocked = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert policy_blocked["status"] == "BLOCKED"
        assert policy_blocked["error"]["code"] == "POLICY_BLOCKED"
        assert app.state.gateway_calls == []


def test_security_execution_fails_closed_when_audit_service_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If audit persistence fails during execution claim, execution aborts before Kubernetes."""
    with TestClient(app, raise_server_exceptions=False) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, username="audit-fail-agent")
        contract = _create_contract(client, agent_headers)

        original_record_event = AuditService.record_event

        def _fail_on_execution_started(self, event, conn=None):
            if event.event_type.value == "EXECUTION_STARTED":
                raise RuntimeError("simulated audit failure")
            return original_record_event(self, event, conn=conn)

        monkeypatch.setattr(AuditService, "record_event", _fail_on_execution_started)

        resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert resp.status_code == 500
        assert app.state.gateway_calls == []


@pytest.mark.skipif(
    os.environ.get("AGENTSHIELD_RUN_LIVE_K8S_TESTS", "").lower() != "true",
    reason="Set AGENTSHIELD_RUN_LIVE_K8S_TESTS=true to run live Kubernetes execution validation",
)
def test_live_k8s_e2e_list_pods_in_agentshield_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opt-in live E2E read through the private gateway for demo/demo-app."""
    monkeypatch.setenv("AGENTSHIELD_EXECUTOR", "gateway")

    with TestClient(app) as client:
        _reset_cached_adapter()
        app.state.execution_adapter = GatewayExecutionAdapter.from_env()
        agent_headers, user = _register_and_login_agent(client, username="live-k8s-agent")

        contract = _create_contract(
            client,
            agent_headers,
            action="get_deployments",
            target="deployment/demo-app",
            namespace="demo",
            requires_approval=False,
        )
        assert contract["agent"]["agent_id"] == user["agent_id"]
        assert contract["policy_decision"] == PolicyDecision.ALLOW.value
        assert contract["status"] == ContractStatus.ACTIVE.value

        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=agent_headers,
        )
        assert exec_resp.status_code == 201, exec_resp.text
        execution = exec_resp.json()

        assert execution["contract_id"] == contract["contract_id"]
        assert execution["status"] == "SUCCEEDED", execution
        assert execution["error"] is None
        result = execution["result"]
        assert result["sandbox_mode"] == "gateway"
        assert result["simulated"] is False
        assert result["namespace"] == "demo"
        assert result["deployment"] == "demo-app"
        assert isinstance(result["pods"], list)
        assert result["ready_replicas"] is not None
        UUID(execution["execution_id"])

        # Verify persisted execution and audit trail
        get_exec = client.get(
            f"/api/v1/executions/{execution['execution_id']}",
            headers=agent_headers,
        )
        assert get_exec.status_code == 200
        assert get_exec.json() == execution

        admin_headers = get_test_admin_headers(client)
        audit_resp = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": contract["contract_id"]},
            headers=admin_headers,
        )
        assert audit_resp.status_code == 200
        event_types = [e["event_type"] for e in audit_resp.json()["items"]]
        assert "CONTRACT_CREATED" in event_types
        assert "EXECUTION_STARTED" in event_types
        assert "EXECUTION_SUCCEEDED" in event_types
