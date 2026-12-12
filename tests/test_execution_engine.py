"""Tests for Step 8 Secure Execution Engine."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.db.database import ContractDatabase
from app.execution.base import ExecutionTimeoutError
from app.execution.sandbox import LocalMockSandboxAdapter
from app.main import app
from app.mcp.gateway import AgentShieldMCPGateway
from app.schemas.v1.audit import AuditEventType, AuditLogListResponse
from app.schemas.v1.common import AgentIdentity
from app.schemas.v1.contracts import ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorCode
from app.schemas.v1.executions import ExecutionResponse, ExecutionStatus
from tests.conftest import get_test_admin_headers

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _contract_payload(
    *,
    action_name: str = "get_pods",
    requires_approval: bool = False,
    max_executions: int = 1,
) -> dict:
    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = action_name
    payload["constraints"]["requires_approval"] = requires_approval
    payload["constraints"]["max_executions"] = max_executions
    return payload


def _register_and_login(client: TestClient, username: str, password: str = "StrongPass123!") -> dict[str, str]:
    reg = client.post("/api/v1/auth/register", json={"username": username, "password": password})
    assert reg.status_code == 201
    login = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_successful_execution_of_allow_contract_and_audit_events(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        contract = ContractResponse.model_validate(
            client.post("/api/v1/contracts", json=_contract_payload(), headers=headers).json()
        )

        exec_resp = client.post(
            "/api/v1/executions",
            json={
                "contract_id": str(contract.contract_id),
                "objective": "Check the approved demo-app remediation",
            },
            headers=headers,
        )
        assert exec_resp.status_code == 201
        execution = ExecutionResponse.model_validate(exec_resp.json())
        assert execution.status == ExecutionStatus.SUCCEEDED
        assert execution.result is not None
        assert execution.result["simulated"] is True
        assert execution.result["parameters"] == contract.action.parameters
        assert execution.error is None

        # Retrieval & listing
        assert client.get(f"/api/v1/executions/{execution.execution_id}", headers=headers).status_code == 200
        listed = client.get("/api/v1/executions", headers=headers).json()
        assert len(listed) == 1

        logs = AuditLogListResponse.model_validate(
            client.get(f"/api/v1/audit-logs?contract_id={contract.contract_id}", headers=headers).json()
        )
        event_types = {item.event_type for item in logs.items}
        assert AuditEventType.EXECUTION_STARTED in event_types
        assert AuditEventType.EXECUTION_SUCCEEDED in event_types
        success_event = next(
            item for item in logs.items
            if item.event_type == AuditEventType.EXECUTION_SUCCEEDED
        )
        assert success_event.metadata["execution_note"] == "Check the approved demo-app remediation"


def test_block_and_unapproved_review_and_revoked_contracts_cannot_execute(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        headers = get_test_admin_headers(client)

        block_c = client.post(
            "/api/v1/contracts",
            json=_contract_payload(action_name="delete_namespace", requires_approval=False),
            headers=headers,
        ).json()
        review_c = client.post(
            "/api/v1/contracts",
            json=_contract_payload(action_name="scale_deployment", requires_approval=True),
            headers=headers,
        ).json()
        rejected_c = client.post(
            "/api/v1/contracts",
            json=_contract_payload(action_name="scale_deployment", requires_approval=True),
            headers=headers,
        ).json()
        client.post(
            "/api/v1/approvals",
            json={
                "contract_id": rejected_c["contract_id"],
                "contract_version": rejected_c["version"],
                "digest": rejected_c["digest"],
                "decision": "REJECT",
            },
            headers=headers,
        )

        for cid, expected_code in (
            (block_c["contract_id"], ErrorCode.POLICY_BLOCKED),
            (review_c["contract_id"], ErrorCode.APPROVAL_REQUIRED),
            (rejected_c["contract_id"], ErrorCode.CONTRACT_REVOKED),
        ):
            res = ExecutionResponse.model_validate(
                client.post("/api/v1/executions", json={"contract_id": cid}, headers=headers).json()
            )
            assert res.status == ExecutionStatus.BLOCKED
            assert res.error is not None
            assert res.error.code == expected_code


def test_approved_review_contract_executes_successfully(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        review_c = client.post(
            "/api/v1/contracts",
            json=_contract_payload(action_name="scale_deployment", requires_approval=True),
            headers=headers,
        ).json()
        assert (
            client.post(
                "/api/v1/approvals",
                json={
                    "contract_id": review_c["contract_id"],
                    "contract_version": review_c["version"],
                    "digest": review_c["digest"],
                    "decision": "APPROVE",
                },
                headers=headers,
            ).status_code
            == 201
        )
        res = ExecutionResponse.model_validate(
            client.post(
                "/api/v1/executions",
                json={"contract_id": review_c["contract_id"]},
                headers=headers,
            ).json()
        )
        assert res.status == ExecutionStatus.SUCCEEDED


def test_expired_and_tampered_digest_and_duplicate_execution_are_blocked(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        c_exp = client.post("/api/v1/contracts", json=_contract_payload(), headers=headers).json()
        c_tamper = client.post("/api/v1/contracts", json=_contract_payload(), headers=headers).json()
        c_dup = client.post(
            "/api/v1/contracts",
            json=_contract_payload(max_executions=1),
            headers=headers,
        ).json()

        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                past_c = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
                past_e = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
                conn.execute(
                    "UPDATE contracts SET created_at = ?, expires_at = ? WHERE contract_id = ?",
                    (past_c, past_e, c_exp["contract_id"]),
                )
                conn.execute(
                    "UPDATE contracts SET digest = ? WHERE contract_id = ?",
                    ("sha256:" + ("0" * 64), c_tamper["contract_id"]),
                )
        finally:
            conn.close()

        exp_res = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c_exp["contract_id"]}, headers=headers).json()
        )
        assert exp_res.status == ExecutionStatus.BLOCKED
        assert exp_res.error is not None and exp_res.error.code == ErrorCode.CONTRACT_EXPIRED

        tamper_res = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c_tamper["contract_id"]}, headers=headers).json()
        )
        assert tamper_res.status == ExecutionStatus.BLOCKED
        assert tamper_res.error is not None and tamper_res.error.code == ErrorCode.DIGEST_MISMATCH

        first_dup = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c_dup["contract_id"]}, headers=headers).json()
        )
        assert first_dup.status == ExecutionStatus.SUCCEEDED

        second_dup = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c_dup["contract_id"]}, headers=headers).json()
        )
        assert second_dup.status == ExecutionStatus.BLOCKED
        assert second_dup.error is not None and second_dup.error.code == ErrorCode.EXECUTION_LIMIT_EXCEEDED


def test_sandbox_unavailable_and_timeout_unknown_not_retried(
    isolated_test_database: Path,
) -> None:
    class TimeoutAdapter:
        def execute(self, contract, *, execution_id, timeout_seconds=30.0):
            raise ExecutionTimeoutError("Sandbox timed out.")

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        c1 = client.post("/api/v1/contracts", json=_contract_payload(), headers=headers).json()
        c2 = client.post("/api/v1/contracts", json=_contract_payload(), headers=headers).json()

        app.state.execution_adapter = LocalMockSandboxAdapter(available=False)
        unavail_res = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c1["contract_id"]}, headers=headers).json()
        )
        assert unavail_res.status == ExecutionStatus.FAILED
        assert unavail_res.error is not None and unavail_res.error.code == ErrorCode.SANDBOX_UNAVAILABLE

        app.state.execution_adapter = TimeoutAdapter()
        unknown_res = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c2["contract_id"]}, headers=headers).json()
        )
        assert unknown_res.status == ExecutionStatus.UNKNOWN

        # UNKNOWN must not be retried
        app.state.execution_adapter = LocalMockSandboxAdapter(available=True)
        retry_res = ExecutionResponse.model_validate(
            client.post("/api/v1/executions", json={"contract_id": c2["contract_id"]}, headers=headers).json()
        )
        assert retry_res.status == ExecutionStatus.BLOCKED
        assert retry_res.error is not None and retry_res.error.code == ErrorCode.EXECUTION_LIMIT_EXCEEDED


def test_execution_rbac_and_ownership_and_mcp_delegation(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        admin_h = get_test_admin_headers(client)
        h_agent1 = _register_and_login(client, "exec-agent1")
        h_agent2 = _register_and_login(client, "exec-agent2")

        # Promote an APPROVER and AUDITOR
        u_app = client.post("/api/v1/auth/register", json={"username": "exec-approver", "password": "StrongPass123!"}).json()
        u_aud = client.post("/api/v1/auth/register", json={"username": "exec-auditor", "password": "StrongPass123!"}).json()
        client.patch(f"/api/v1/admin/users/{u_app['user_id']}/role", json={"role": "APPROVER"}, headers=admin_h)
        client.patch(f"/api/v1/admin/users/{u_aud['user_id']}/role", json={"role": "AUDITOR"}, headers=admin_h)
        h_approver = {
            "Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'username': 'exec-approver', 'password': 'StrongPass123!'}).json()['access_token']}"
        }
        h_auditor = {
            "Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'username': 'exec-auditor', 'password': 'StrongPass123!'}).json()['access_token']}"
        }

        c1 = client.post("/api/v1/contracts", json=_contract_payload(), headers=h_agent1).json()

        # AGENT2, APPROVER, AUDITOR cannot execute
        assert client.post("/api/v1/executions", json={"contract_id": c1["contract_id"]}, headers=h_agent2).status_code == 403
        assert client.post("/api/v1/executions", json={"contract_id": c1["contract_id"]}, headers=h_approver).status_code == 403
        assert client.post("/api/v1/executions", json={"contract_id": c1["contract_id"]}, headers=h_auditor).status_code == 403

        # AGENT1 executes own contract; AUDITOR can read it, AGENT2 cannot
        ex1 = client.post("/api/v1/executions", json={"contract_id": c1["contract_id"]}, headers=h_agent1).json()
        assert ex1["status"] == "SUCCEEDED"
        assert client.get(f"/api/v1/executions/{ex1['execution_id']}", headers=h_auditor).status_code == 200
        assert client.get(f"/api/v1/executions/{ex1['execution_id']}", headers=h_agent2).status_code == 403

    # MCP Gateway delegates execution to ExecutionService when authenticated & execute=True
    gateway = AgentShieldMCPGateway(db_path=isolated_test_database)
    mcp_res = gateway.evaluate_action(
        action="get_pods",
        target="deployment/demo-app",
        namespace="demo",
        agent_id="spoofed",
        agent_name="Spoofed",
        requested_by="spoofed",
        requires_approval=False,
        authenticated_agent=AgentIdentity(agent_id="mcp-exec-agent", agent_name="MCP Exec"),
        execute=True,
    )
    assert mcp_res["executed"] is True
    assert mcp_res["execution_status"] == "SUCCEEDED"
    assert UUID(mcp_res["execution_id"])
