"""Tests for Step 7 Authentication, RBAC, Identity Binding, and Audit Events."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db.database import ContractDatabase
from app.main import app
from app.mcp.gateway import AgentShieldMCPGateway
from app.schemas.v1.audit import AuditEventType, AuditLogListResponse
from app.schemas.v1.auth import UserRole
from app.schemas.v1.common import AgentIdentity
from app.utils.security import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _contract_payload(
    *,
    action_name: str = "scale_deployment",
    requires_approval: bool = True,
    agent_id: str = "spoofed-agent",
    requested_by: str = "spoofed-user",
) -> dict:
    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["agent"]["agent_id"] = agent_id
    payload["requested_by"] = requested_by
    payload["action"]["action"] = action_name
    payload["constraints"]["requires_approval"] = requires_approval
    return payload


def _register_and_login(
    client: TestClient,
    username: str,
    password: str = "StrongPass123!",
) -> tuple[dict, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": password},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert login.status_code == 200
    body = login.json()
    return body["user"], body["access_token"]


def _login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_argon2_password_hashing_and_verification() -> None:
    hashed = hash_password("MySecretPass123!")
    assert hashed.startswith("$argon2")
    assert "MySecretPass123!" not in hashed
    assert verify_password("MySecretPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False


def test_jwt_creation_validation_and_expiration() -> None:
    from uuid import uuid4

    uid = uuid4()
    token, expires_in = create_access_token(
        user_id=uid,
        username="agent-a",
        role=UserRole.AGENT,
        agent_id="agent-a",
    )
    assert expires_in > 0
    claims = decode_access_token(token)
    assert claims.sub == uid
    assert claims.role == UserRole.AGENT

    expired_token, _ = create_access_token(
        user_id=uid,
        username="agent-a",
        role=UserRole.AGENT,
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(TokenError):
        decode_access_token(expired_token)

    with pytest.raises(TokenError):
        decode_access_token("not.a.valid.jwt")


def test_missing_authentication_returns_401() -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/contracts").status_code == 401
        assert client.post("/api/v1/contracts", json=_contract_payload()).status_code == 401
        assert client.get("/api/v1/audit-logs").status_code == 401
        assert client.get("/api/v1/admin/users").status_code == 401


def test_registration_prevents_privilege_escalation() -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/auth/register",
            json={"username": "attacker", "password": "Password123!", "role": "ADMIN"},
        )
        assert resp.status_code == 422

        user, token = _register_and_login(client, "normal-user")
        assert user["role"] == "AGENT"
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["role"] == "AGENT"


def test_admin_provisioning_and_rbac_matrix_enforcement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTSHIELD_ADMIN_USERNAME", "root-admin")
    monkeypatch.setenv("AGENTSHIELD_ADMIN_PASSWORD", "AdminSecret123!")

    with TestClient(app) as client:
        admin_headers = _login_headers(client, "root-admin", "AdminSecret123!")

        agent1, t1 = _register_and_login(client, "agent1")
        agent2, t2 = _register_and_login(client, "agent2")
        approver_user, t_approver = _register_and_login(client, "approver1")
        auditor_user, t_auditor = _register_and_login(client, "auditor1")

        # Promote approver1 and auditor1 via ADMIN
        r_app = client.patch(
            f"/api/v1/admin/users/{approver_user['user_id']}/role",
            json={"role": "APPROVER"},
            headers=admin_headers,
        )
        assert r_app.status_code == 200
        assert r_app.json()["role"] == "APPROVER"

        r_aud = client.patch(
            f"/api/v1/admin/users/{auditor_user['user_id']}/role",
            json={"role": "AUDITOR"},
            headers=admin_headers,
        )
        assert r_aud.status_code == 200
        assert r_aud.json()["role"] == "AUDITOR"

        # Re-login to get updated role claims
        h_agent1 = {"Authorization": f"Bearer {t1}"}
        h_agent2 = {"Authorization": f"Bearer {t2}"}
        h_approver = _login_headers(client, "approver1", "StrongPass123!")
        h_auditor = _login_headers(client, "auditor1", "StrongPass123!")

        # AGENT submits contract; server binds agent_id & requested_by (anti-impersonation)
        c1_resp = client.post(
            "/api/v1/contracts",
            json=_contract_payload(agent_id="spoofed-id", requested_by="spoofed-user"),
            headers=h_agent1,
        )
        assert c1_resp.status_code == 201
        c1 = c1_resp.json()
        assert c1["agent"]["agent_id"] == agent1["agent_id"]

        # AGENT2 cannot see AGENT1's contract
        assert client.get(f"/api/v1/contracts/{c1['contract_id']}", headers=h_agent2).status_code == 403
        assert client.get("/api/v1/contracts", headers=h_agent2).json() == []

        # AGENT cannot approve or read audit logs
        assert (
            client.post(
                "/api/v1/approvals",
                json={
                    "contract_id": c1["contract_id"],
                    "contract_version": c1["version"],
                    "digest": c1["digest"],
                    "decision": "APPROVE",
                },
                headers=h_agent1,
            ).status_code
            == 403
        )
        assert client.get("/api/v1/audit-logs", headers=h_agent1).status_code == 403

        # APPROVER can view & approve, but cannot read audit logs or create contracts
        assert client.get("/api/v1/contracts", headers=h_approver).status_code == 200
        assert (
            client.post(
                "/api/v1/approvals",
                json={
                    "contract_id": c1["contract_id"],
                    "contract_version": c1["version"],
                    "digest": c1["digest"],
                    "decision": "APPROVE",
                },
                headers=h_approver,
            ).status_code
            == 201
        )
        assert client.get("/api/v1/audit-logs", headers=h_approver).status_code == 403

        # AUDITOR can read audit logs, but cannot create contracts or approve
        logs_resp = client.get("/api/v1/audit-logs", headers=h_auditor)
        assert logs_resp.status_code == 200
        logs = AuditLogListResponse.model_validate(logs_resp.json())
        event_types = {item.event_type for item in logs.items}
        assert AuditEventType.AUTH_REGISTERED in event_types
        assert AuditEventType.AUTH_LOGIN_SUCCEEDED in event_types
        assert AuditEventType.ADMIN_ROLE_CHANGED in event_types
        assert AuditEventType.AUTHORIZATION_DENIED in event_types

        # Failed login records AUTH_LOGIN_FAILED
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"username": "agent1", "password": "WrongPassword!"},
        )
        assert bad_login.status_code == 401
        logs_after = AuditLogListResponse.model_validate(
            client.get("/api/v1/audit-logs", headers=h_auditor).json()
        )
        assert any(
            item.event_type == AuditEventType.AUTH_LOGIN_FAILED for item in logs_after.items
        )


def test_mcp_identity_binding_and_stdio_limitation(
    isolated_test_database: Path,
) -> None:
    gateway = AgentShieldMCPGateway(db_path=isolated_test_database)

    # Unauthenticated stdio explicitly reports authenticated=False
    unauth = gateway.evaluate_action(
        action="get_pods",
        target="pod/api-0",
        namespace="default",
        agent_id="self-reported-agent",
        agent_name="Self Reported",
        requested_by="self-reported-user",
        requires_approval=False,
    )
    assert unauth["authenticated"] is False
    assert unauth["auth_mode"] == "unauthenticated_stdio"

    # Authenticated principal overrides client-supplied agent_id
    auth = gateway.evaluate_action(
        action="get_pods",
        target="pod/api-0",
        namespace="default",
        agent_id="spoofed-agent",
        agent_name="Spoofed",
        requested_by="spoofed-user",
        requires_approval=False,
        authenticated_agent=AgentIdentity(
            agent_id="verified-agent-99",
            agent_name="Verified Agent 99",
        ),
    )
    assert auth["authenticated"] is True
    assert auth["auth_mode"] == "authenticated_principal"
    assert auth["agent_id"] == "verified-agent-99"


def test_unauthenticated_mcp_stdio_fails_closed_by_default_and_in_production(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway = AgentShieldMCPGateway(db_path=isolated_test_database)

    for action_name, req_approval in (
        ("get_pods", False),
        ("scale_deployment", True),
        ("delete_namespace", False),
    ):
        res = gateway.evaluate_action(
            action=action_name,
            target="deployment/api",
            namespace="default",
            agent_id="unauth-agent",
            agent_name="Unauth",
            requested_by="unauth",
            requires_approval=req_approval,
        )
        assert res["decision"] == "BLOCK"
        assert res["authorized"] is False
        assert res["executed"] is False
        assert res["authenticated"] is False
        assert res["auth_mode"] == "unauthenticated_stdio"
        assert res["contract_id"] is None

    db = ContractDatabase(db_path=isolated_test_database)
    assert db.list_contracts() == []

    # Production must ignore AGENTSHIELD_ALLOW_UNAUTHENTICATED_MCP=true
    monkeypatch.setenv("AGENTSHIELD_ENV", "production")
    monkeypatch.setenv("AGENTSHIELD_ALLOW_UNAUTHENTICATED_MCP", "true")
    prod_res = gateway.evaluate_action(
        action="get_pods",
        target="pod/api-0",
        namespace="default",
        agent_id="unauth-agent",
        agent_name="Unauth",
        requested_by="unauth",
        requires_approval=False,
    )
    assert prod_res["decision"] == "BLOCK"
    assert prod_res["contract_id"] is None


def test_production_requires_jwt_secret_at_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTSHIELD_ENV", "production")
    monkeypatch.delenv("AGENTSHIELD_JWT_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="AGENTSHIELD_JWT_SECRET"):
        with TestClient(app):
            pass

    monkeypatch.setenv("AGENTSHIELD_JWT_SECRET", "   ")
    with pytest.raises(RuntimeError, match="AGENTSHIELD_JWT_SECRET"):
        with TestClient(app):
            pass

    monkeypatch.setenv("AGENTSHIELD_JWT_SECRET", "prod-super-secret-signing-key-32bytes!")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_approver_and_admin_identities_recorded_in_approval_audit_logs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTSHIELD_ADMIN_USERNAME", "root-admin")
    monkeypatch.setenv("AGENTSHIELD_ADMIN_PASSWORD", "AdminSecret123!")

    with TestClient(app) as client:
        admin_headers = _login_headers(client, "root-admin", "AdminSecret123!")
        agent_user, agent_token = _register_and_login(client, "agent-req")
        approver_user, _ = _register_and_login(client, "approver-alice")
        client.patch(
            f"/api/v1/admin/users/{approver_user['user_id']}/role",
            json={"role": "APPROVER"},
            headers=admin_headers,
        )
        approver_headers = _login_headers(client, "approver-alice", "StrongPass123!")
        agent_headers = {"Authorization": f"Bearer {agent_token}"}

        c1 = client.post(
            "/api/v1/contracts",
            json=_contract_payload(),
            headers=agent_headers,
        ).json()
        c2 = client.post(
            "/api/v1/contracts",
            json=_contract_payload(),
            headers=agent_headers,
        ).json()

        assert (
            client.post(
                "/api/v1/approvals",
                json={
                    "contract_id": c1["contract_id"],
                    "contract_version": c1["version"],
                    "digest": c1["digest"],
                    "decision": "APPROVE",
                },
                headers=approver_headers,
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/approvals",
                json={
                    "contract_id": c2["contract_id"],
                    "contract_version": c2["version"],
                    "digest": c2["digest"],
                    "decision": "REJECT",
                },
                headers=admin_headers,
            ).status_code
            == 201
        )

        logs_c1 = AuditLogListResponse.model_validate(
            client.get(f"/api/v1/audit-logs?contract_id={c1['contract_id']}", headers=admin_headers).json()
        )
        granted = next(i for i in logs_c1.items if i.event_type == AuditEventType.APPROVAL_GRANTED)
        assert granted.metadata is not None
        assert granted.metadata["approved_by"] == "approver-alice"
        assert granted.requested_by == "agent-req"

        logs_c2 = AuditLogListResponse.model_validate(
            client.get(f"/api/v1/audit-logs?contract_id={c2['contract_id']}", headers=admin_headers).json()
        )
        rejected = next(i for i in logs_c2.items if i.event_type == AuditEventType.APPROVAL_REJECTED)
        assert rejected.metadata is not None
        assert rejected.metadata["approved_by"] == "root-admin"
        assert rejected.requested_by == "agent-req"
