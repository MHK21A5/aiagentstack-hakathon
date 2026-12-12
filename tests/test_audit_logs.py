"""Tests for Step 6 Audit Logging & Observability."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import anyio
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.db.database import ContractDatabase
from app.main import app
from app.mcp.server import create_mcp_server
from app.schemas.v1.approvals import ApprovalStatus
from app.schemas.v1.audit import AuditEventType, AuditLogEntry, AuditLogListResponse
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractResponse, ContractStatus
from app.services.audit_service import AuditService, redact_sensitive_data
from app.services.contract_service import ContractService
from tests.conftest import get_test_admin_headers

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _contract_payload(
    *,
    action_name: str = "scale_deployment",
    requires_approval: bool = True,
    agent_id: str = "agent-k8s-remediator-01",
) -> dict:
    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["agent"]["agent_id"] = agent_id
    payload["action"]["action"] = action_name
    payload["constraints"]["requires_approval"] = requires_approval
    return payload


def test_audit_log_entry_schema_validation() -> None:
    entry = AuditLogEntry(
        event_id=uuid4(),
        timestamp=datetime.now(timezone.utc),
        event_type=AuditEventType.CONTRACT_CREATED,
        agent_id="agent-1",
        requested_by="sre@agentshield.local",
        contract_id=uuid4(),
        contract_version=1,
        action_name="get_pods",
        decision=PolicyDecision.ALLOW,
        contract_status=ContractStatus.ACTIVE,
        reason="Action allowed.",
        metadata={"namespace": "default"},
    )
    assert entry.decision == PolicyDecision.ALLOW

    with pytest.raises(ValidationError):
        AuditLogEntry.model_validate(
            {
                **entry.model_dump(mode="json"),
                "unexpected": "forbidden",
            }
        )


def test_secret_redaction_strips_sensitive_keys_and_tokens() -> None:
    raw = {
        "api_key": "sk-supersecret123456",
        "nested": {
            "password": "my-password",
            "kubeconfig": "cluster-cert",
            "safe_note": "Bearer eyJhbGciOiJIUzI1NiJ9.abc.def",
        },
        "items": ["ghp_abcdefghij123456", "normal-value"],
    }
    redacted = redact_sensitive_data(raw)

    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["password"] == "[REDACTED]"
    assert redacted["nested"]["kubeconfig"] == "[REDACTED]"
    assert "[REDACTED]" in redacted["nested"]["safe_note"]
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted["nested"]["safe_note"]
    assert redacted["items"][0] == "[REDACTED]"
    assert redacted["items"][1] == "normal-value"


def test_contract_creation_and_approval_record_audit_events(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        create_resp = client.post(
            "/api/v1/contracts",
            json=_contract_payload(action_name="scale_deployment", requires_approval=True),
        )
        assert create_resp.status_code == 201
        contract = ContractResponse.model_validate(create_resp.json())

        approve_resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )
        assert approve_resp.status_code == 201

        logs_resp = client.get(f"/api/v1/audit-logs?contract_id={contract.contract_id}")
        assert logs_resp.status_code == 200
        page = AuditLogListResponse.model_validate(logs_resp.json())
        assert page.total == 2
        types = {item.event_type for item in page.items}
        assert types == {AuditEventType.CONTRACT_CREATED, AuditEventType.APPROVAL_GRANTED}

        granted = next(
            item for item in page.items if item.event_type == AuditEventType.APPROVAL_GRANTED
        )
        assert granted.approval_status == ApprovalStatus.APPROVED
        assert granted.contract_status == ContractStatus.ACTIVE

        single_resp = client.get(f"/api/v1/audit-logs/{granted.event_id}")
        assert single_resp.status_code == 200
        assert AuditLogEntry.model_validate(single_resp.json()) == granted

        missing_resp = client.get(f"/api/v1/audit-logs/{uuid4()}")
        assert missing_resp.status_code == 404
        from app.schemas.v1.errors import ErrorCode, ErrorResponse

        missing_err = ErrorResponse.model_validate(missing_resp.json())
        assert missing_err.error.code == ErrorCode.AUDIT_EVENT_NOT_FOUND


def test_rejection_and_expired_contract_record_audit_events(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        c1 = ContractResponse.model_validate(
            client.post("/api/v1/contracts", json=_contract_payload()).json()
        )
        reject_resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(c1.contract_id),
                "contract_version": c1.version,
                "digest": c1.digest,
                "decision": "REJECT",
            },
        )
        assert reject_resp.status_code == 201

        c2 = ContractResponse.model_validate(
            client.post("/api/v1/contracts", json=_contract_payload()).json()
        )
        past_created = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        past_expires = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute(
                    "UPDATE contracts SET created_at = ?, expires_at = ? WHERE contract_id = ?",
                    (past_created, past_expires, str(c2.contract_id)),
                )
        finally:
            conn.close()

        expired_resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(c2.contract_id),
                "contract_version": c2.version,
                "digest": c2.digest,
                "decision": "APPROVE",
            },
        )
        assert expired_resp.status_code == 409

        c1_logs = AuditLogListResponse.model_validate(
            client.get(f"/api/v1/audit-logs?contract_id={c1.contract_id}").json()
        )
        assert any(item.event_type == AuditEventType.APPROVAL_REJECTED for item in c1_logs.items)

        c2_logs = AuditLogListResponse.model_validate(
            client.get(f"/api/v1/audit-logs?contract_id={c2.contract_id}").json()
        )
        failed = [item for item in c2_logs.items if item.event_type == AuditEventType.APPROVAL_FAILED]
        assert len(failed) == 1
        assert failed[0].contract_status == ContractStatus.EXPIRED


def test_mcp_allow_review_block_record_single_audit_event_each(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTSHIELD_ALLOW_UNAUTHENTICATED_MCP", "true")
    server = create_mcp_server(db_path=isolated_test_database)

    anyio.run(
        server.call_tool,
        "get_pods",
        {
            "target": "deployment/demo-app",
            "namespace": "demo",
            "agent_id": "agent-allow",
            "agent_name": "Allow Agent",
            "requested_by": "sre@agentshield.local",
            "requires_approval": False,
        },
    )
    anyio.run(
        server.call_tool,
        "scale_deployment",
        {
            "target": "deployment/demo-app",
            "replicas": 2,
            "namespace": "demo",
            "agent_id": "agent-review",
            "agent_name": "Review Agent",
            "requested_by": "sre@agentshield.local",
        },
    )
    anyio.run(
        server.call_tool,
        "evaluate_k8s_action",
        {
            "action": "delete_namespace",
            "target": "namespace/default",
            "namespace": "default",
            "agent_id": "agent-block",
            "agent_name": "Block Agent",
            "requested_by": "sre@agentshield.local",
            "requires_approval": False,
        },
    )

    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        all_logs = AuditLogListResponse.model_validate(client.get("/api/v1/audit-logs").json())
        mcp_logs = [
            item for item in all_logs.items if item.event_type == AuditEventType.MCP_ACTION_EVALUATED
        ]
        assert len(mcp_logs) == 3
        assert {item.decision for item in mcp_logs} == {
            PolicyDecision.ALLOW,
            PolicyDecision.REVIEW,
            PolicyDecision.BLOCK,
        }

        # Filtering & pagination
        blocked_only = AuditLogListResponse.model_validate(
            client.get("/api/v1/audit-logs?decision=BLOCK&action_name=delete_namespace").json()
        )
        assert blocked_only.total == 1
        assert blocked_only.items[0].agent_id == "agent-block"

        paged = AuditLogListResponse.model_validate(
            client.get("/api/v1/audit-logs?limit=2&offset=1").json()
        )
        assert paged.total == 5
        assert len(paged.items) == 2
        assert paged.limit == 2
        assert paged.offset == 1


def test_audit_immutability_and_no_write_endpoints(isolated_test_database: Path) -> None:
    assert not hasattr(AuditService, "update_event")
    assert not hasattr(AuditService, "delete_event")
    assert not hasattr(ContractDatabase, "update_audit_log")
    assert not hasattr(ContractDatabase, "delete_audit_log")

    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        assert client.post("/api/v1/audit-logs", json={}).status_code == 405
        assert client.delete(f"/api/v1/audit-logs/{uuid4()}").status_code == 405
        assert client.patch(f"/api/v1/audit-logs/{uuid4()}", json={}).status_code == 405


def test_audit_logging_failure_rolls_back_contract_creation(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = ContractDatabase(db_path=isolated_test_database)
    db.init_db()
    service = ContractService(database=db)

    def _fail_audit(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError("simulated audit write failure")

    monkeypatch.setattr(db, "insert_audit_log_in_tx", _fail_audit)

    from app.schemas.v1.contracts import ContractCreate

    payload = ContractCreate.model_validate(
        _contract_payload(action_name="get_pods", requires_approval=False)
    )
    with pytest.raises(sqlite3.OperationalError):
        service.create_contract(payload)

    assert db.list_contracts() == []


def test_sqlite_triggers_block_direct_update_and_delete_on_audit_logs(
    isolated_test_database: Path,
) -> None:
    db = ContractDatabase(db_path=isolated_test_database)
    db.init_db()
    # Calling init_db a second time must remain idempotent
    db.init_db()

    audit_service = AuditService(database=db)
    entry = audit_service.build_event(
        event_type=AuditEventType.CONTRACT_CREATED,
        agent_id="agent-1",
        requested_by="sre@agentshield.local",
        contract_id=uuid4(),
        contract_version=1,
        action_name="get_pods",
        decision=PolicyDecision.ALLOW,
        contract_status=ContractStatus.ACTIVE,
        reason="Allowed",
    )
    audit_service.record_event(entry)
    assert db.get_audit_log(entry.event_id) == entry

    conn = sqlite3.connect(isolated_test_database)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute(
                "UPDATE audit_logs SET reason = 'tampered' WHERE event_id = ?",
                (str(entry.event_id),),
            )
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute(
                "DELETE FROM audit_logs WHERE event_id = ?",
                (str(entry.event_id),),
            )
    finally:
        conn.close()

    assert db.get_audit_log(entry.event_id) == entry


def test_approval_audit_logging_failure_rolls_back_approval_and_contract(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        client.headers.update(get_test_admin_headers(client))
        create_resp = client.post(
            "/api/v1/contracts",
            json=_contract_payload(action_name="scale_deployment", requires_approval=True),
        )
        assert create_resp.status_code == 201
        contract = ContractResponse.model_validate(create_resp.json())
        assert contract.status == ContractStatus.PENDING_APPROVAL

        database: ContractDatabase = app.state.database

        def _fail_audit(*_args: object, **_kwargs: object) -> None:
            raise sqlite3.OperationalError("simulated approval audit failure")

        monkeypatch.setattr(database, "insert_audit_log_in_tx", _fail_audit)

        approve_resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )
        assert approve_resp.status_code == 500

    reopened = ContractDatabase(db_path=isolated_test_database)
    persisted_contract = reopened.get_contract(contract.contract_id)
    assert persisted_contract is not None
    assert persisted_contract.status == ContractStatus.PENDING_APPROVAL
    assert reopened.get_approval_for_contract(contract.contract_id, contract.version) is None
    logs, total = reopened.list_audit_logs(contract_id=contract.contract_id)
    assert total == 1
    assert logs[0].event_type == AuditEventType.CONTRACT_CREATED


def test_secret_redaction_handles_pem_private_keys_and_aws_access_keys() -> None:
    raw = {
        "notes": "Key: -----BEGIN RSA PRIVATE KEY----- MIIEowIBAAK...",
        "nested": {
            "aws_id": "AKIAIOSFODNN7EXAMPLE",
            "list_vals": [
                "-----BEGIN EC PRIVATE KEY-----",
                {"inner": "using AKIA1234567890ABCDEF"},
            ],
        },
    }
    redacted = redact_sensitive_data(raw)

    assert "BEGIN RSA PRIVATE KEY" not in redacted["notes"]
    assert "[REDACTED]" in redacted["notes"]
    assert redacted["nested"]["aws_id"] == "[REDACTED]"
    assert redacted["nested"]["list_vals"][0] == "[REDACTED]"
    assert "AKIA1234567890ABCDEF" not in redacted["nested"]["list_vals"][1]["inner"]
    assert "[REDACTED]" in redacted["nested"]["list_vals"][1]["inner"]
