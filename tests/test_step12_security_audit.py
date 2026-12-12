"""Step 12 — Security Audit Regression Tests for Backend Hardening."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.execution.gateway_client import GatewayExecutionAdapter
from app.main import app
from app.mcp.gateway import AgentShieldMCPGateway
from app.mcp.server import main as mcp_main
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.common import AgentIdentity, PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorCode
from app.schemas.v1.executions import ExecutionStatus
from app.services.policy import PolicyEvaluator
from tests.conftest import get_test_admin_headers

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_sec01_registration_prevents_agent_id_hijacking_and_duplicate_assignment(
    isolated_test_database: Path,
) -> None:
    """[SEC-01] Self-registration cannot claim another agent_id and admin collisions return 409."""
    with TestClient(app) as client:
        admin_h = get_test_admin_headers(client)

        r_alice = client.post(
            "/api/v1/auth/register",
            json={"username": "alice", "password": "StrongPassword123!"},
        )
        assert r_alice.status_code == 201
        alice = r_alice.json()
        assert alice["agent_id"] == "agent-alice"

        # Attacker attempts to claim victim's agent_id during public registration
        r_eve = client.post(
            "/api/v1/auth/register",
            json={
                "username": "eve",
                "password": "StrongPassword123!",
                "agent_id": "agent-alice",
            },
        )
        assert r_eve.status_code == 403

        # Registering eve normally then checking admin duplicate agent_id collision -> 409
        r_eve_ok = client.post(
            "/api/v1/auth/register",
            json={"username": "eve", "password": "StrongPassword123!"},
        )
        assert r_eve_ok.status_code == 201
        eve = r_eve_ok.json()

        r_dup = client.patch(
            f"/api/v1/admin/users/{eve['user_id']}/role",
            json={"role": "AGENT", "agent_id": "agent-alice"},
            headers=admin_h,
        )
        assert r_dup.status_code == 409

        logs = client.get("/api/v1/audit-logs", headers=admin_h).json()["items"]
        assert any(
            e["event_type"] == AuditEventType.AUTHORIZATION_DENIED.value
            and (e.get("metadata") or {}).get("claimed_agent_id") == "agent-alice"
            for e in logs
        )


def test_sec02_production_rejects_weak_jwt_secret_bad_ttl_and_weak_admin_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[SEC-02] Production startup fails closed on <32-byte JWT secrets, invalid TTL, or short admin password."""
    monkeypatch.setenv("AGENTSHIELD_ENV", "production")
    monkeypatch.setenv("AGENTSHIELD_JWT_SECRET", "too-short-secret")
    with pytest.raises(RuntimeError, match="AGENTSHIELD_JWT_SECRET"):
        with TestClient(app):
            pass

    monkeypatch.setenv("AGENTSHIELD_JWT_SECRET", "prod-super-secret-signing-key-32bytes!")
    monkeypatch.setenv("AGENTSHIELD_JWT_EXPIRE_MINUTES", "-5")
    with pytest.raises(RuntimeError, match="AGENTSHIELD_JWT_EXPIRE_MINUTES"):
        with TestClient(app):
            pass

    monkeypatch.delenv("AGENTSHIELD_JWT_EXPIRE_MINUTES", raising=False)
    monkeypatch.setenv("AGENTSHIELD_ADMIN_USERNAME", "prod-admin")
    monkeypatch.setenv("AGENTSHIELD_ADMIN_PASSWORD", "1234")
    with pytest.raises(RuntimeError, match="AGENTSHIELD_ADMIN_PASSWORD"):
        with TestClient(app):
            pass


def test_sec03_stale_jwt_invalidated_after_role_or_agent_id_change() -> None:
    """[SEC-03] Existing JWTs become invalid (401) as soon as role or agent_id changes."""
    with TestClient(app) as client:
        admin_h = get_test_admin_headers(client)
        r = client.post(
            "/api/v1/auth/register",
            json={"username": "role-change-user", "password": "StrongPassword123!"},
        )
        assert r.status_code == 201
        user = r.json()
        old_headers = _login_headers(client, "role-change-user", "StrongPassword123!")

        assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 200

        # Admin updates role -> stale JWT must be rejected immediately
        upd = client.patch(
            f"/api/v1/admin/users/{user['user_id']}/role",
            json={"role": "APPROVER"},
            headers=admin_h,
        )
        assert upd.status_code == 200
        assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401

        # Fresh login succeeds with updated role
        new_headers = _login_headers(client, "role-change-user", "StrongPassword123!")
        me = client.get("/api/v1/auth/me", headers=new_headers)
        assert me.status_code == 200
        assert me.json()["role"] == "APPROVER"


def test_sec04_resource_target_traversal_blocked_by_policy_and_gateway_adapter() -> None:
    """[SEC-04] Path-traversal or out-of-scope targets never reach the private gateway."""
    evaluator = PolicyEvaluator()
    constraints = ContractConstraints(requires_approval=False, max_executions=1, expires_in_seconds=600)

    for bad_target in ("pod/../../kube-system", "pod/a/b", "pod/", "deployment/demo-app/extra", "secret/db"):
        res = evaluator.evaluate(
            action=ActionRequest(
                action="describe_pod",
                target=bad_target,
                namespace="agentshield",
                parameters={},
            ),
            constraints=constraints,
        )
        assert res.decision == PolicyDecision.BLOCK
        assert res.initial_status == ContractStatus.REVOKED

    calls: list[httpx.Request] = []
    adapter = GatewayExecutionAdapter(
        "http://gateway.test:9001",
        "test-secret",
        transport=httpx.MockTransport(
            lambda request: (calls.append(request), httpx.Response(200, json={"decision": "ALLOW"}))[1]
        ),
    )
    now = datetime.now(timezone.utc)
    bad_contract = ContractResponse(
        contract_id=uuid4(),
        version=1,
        status=ContractStatus.ACTIVE,
        agent=AgentIdentity(agent_id="agent-1", agent_name="Agent 1"),
        action=ActionRequest(
            action="describe_pod",
            target="pod/../../secrets",
            namespace="agentshield",
            parameters={},
        ),
        constraints=constraints,
        policy_decision=PolicyDecision.ALLOW,
        digest="sha256:" + ("a" * 64),
        created_at=now,
        expires_at=now + timedelta(seconds=600),
    )
    adapter_res = adapter.execute(bad_contract, execution_id=uuid4())
    assert adapter_res.status == ExecutionStatus.BLOCKED
    assert adapter_res.error is not None and adapter_res.error.code == ErrorCode.POLICY_BLOCKED
    assert calls == []


def test_sec06_login_uniform_error_for_unknown_bad_password_and_inactive_user(
    isolated_test_database: Path,
) -> None:
    """[SEC-06] Login returns a uniform error message for disabled accounts, wrong passwords, and unknown users."""
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"username": "disabled-agent", "password": "StrongPassword123!"},
        )
        assert reg.status_code == 201
        user_id = reg.json()["user_id"]

        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute("UPDATE users SET is_active = 0 WHERE user_id = ?", (user_id,))
        finally:
            conn.close()

        unknown_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "nonexistent-user", "password": "StrongPassword123!"},
        )
        wrong_pw_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "disabled-agent", "password": "WrongPassword!"},
        )
        inactive_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "disabled-agent", "password": "StrongPassword123!"},
        )

        assert unknown_resp.status_code == 401
        assert wrong_pw_resp.status_code == 401
        assert inactive_resp.status_code == 401
        assert unknown_resp.json()["detail"] == wrong_pw_resp.json()["detail"] == inactive_resp.json()["detail"]


def test_sec07_security_headers_prod_docs_hidden_and_body_size_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[SEC-07] Enforce security headers, production docs hiding, and max request size limits."""
    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers["X-Content-Type-Options"] == "nosniff"
        assert health.headers["X-Frame-Options"] == "DENY"
        assert health.headers["Referrer-Policy"] == "no-referrer"
        assert health.headers["Cache-Control"] == "no-store"

    # Production mode hides /docs and /openapi.json unless AGENTSHIELD_ENABLE_DOCS=true
    monkeypatch.setenv("AGENTSHIELD_ENV", "production")
    monkeypatch.setenv("AGENTSHIELD_JWT_SECRET", "prod-super-secret-signing-key-32bytes!")
    monkeypatch.setenv("AGENTSHIELD_MAX_REQUEST_BYTES", "64")
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404

        oversized = client.post(
            "/api/v1/auth/login",
            json={"username": "someuser", "password": "x" * 120},
        )
        assert oversized.status_code == 413


def test_sec08_unauthenticated_mcp_audited_and_prod_blocks_network_transport(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[SEC-08] Unauthenticated MCP stdio denials are audited safely and prod rejects network transports."""
    gateway = AgentShieldMCPGateway(db_path=isolated_test_database)
    res = gateway.evaluate_action(
        action="bad action!",
        target="pods",
        namespace="agentshield",
        agent_id="bad id!!",
        agent_name="Bad",
        requested_by="bad requester!",
        requires_approval=False,
    )
    assert res["decision"] == "BLOCK"
    assert res["contract_id"] is None
    assert gateway.database.list_contracts() == []

    events, _ = gateway.database.list_audit_logs(limit=20, offset=0)
    assert any(
        e.event_type == AuditEventType.AUTHORIZATION_DENIED
        and (e.metadata or {}).get("auth_mode") == "unauthenticated_stdio"
        for e in events
    )

    monkeypatch.setenv("AGENTSHIELD_ENV", "production")
    monkeypatch.setenv("AGENTSHIELD_MCP_TRANSPORT", "streamable-http")
    with pytest.raises(RuntimeError, match="network MCP transports"):
        mcp_main()


def test_sec09_revoke_audits_cross_agent_denial_and_marks_expired_contracts(
    isolated_test_database: Path,
) -> None:
    """[SEC-09] Cross-agent revoke logs AUTHORIZATION_DENIED and expired revoke marks contract EXPIRED."""
    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = "get_deployments"
    payload["action"]["target"] = "deployment/demo-app"
    payload["action"]["namespace"] = "demo"
    payload["action"]["parameters"] = {}
    payload["constraints"]["requires_approval"] = False

    with TestClient(app) as client:
        admin_h = get_test_admin_headers(client)
        assert client.post("/api/v1/auth/register", json={"username": "rev-owner", "password": "StrongPassword123!"}).status_code == 201
        assert client.post("/api/v1/auth/register", json={"username": "rev-other", "password": "StrongPassword123!"}).status_code == 201
        owner_h = _login_headers(client, "rev-owner", "StrongPassword123!")
        other_h = _login_headers(client, "rev-other", "StrongPassword123!")

        c1 = client.post("/api/v1/contracts", json=payload, headers=owner_h).json()
        cid = c1["contract_id"]

        deny = client.post(f"/api/v1/contracts/{cid}/revoke", headers=other_h)
        assert deny.status_code == 403

        past_c = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        past_e = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute(
                    "UPDATE contracts SET created_at = ?, expires_at = ? WHERE contract_id = ?",
                    (past_c, past_e, cid),
                )
        finally:
            conn.close()

        exp_resp = client.post(f"/api/v1/contracts/{cid}/revoke", headers=owner_h)
        assert exp_resp.status_code == 409

        refreshed = client.get(f"/api/v1/contracts/{cid}", headers=owner_h).json()
        assert refreshed["status"] == "EXPIRED"

        logs = client.get("/api/v1/audit-logs", headers=admin_h).json()["items"]
        assert any(
            e["event_type"] == AuditEventType.AUTHORIZATION_DENIED.value
            and (e.get("metadata") or {}).get("resource") == f"POST /api/v1/contracts/{cid}/revoke"
            for e in logs
        )
