from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.authority import create_authority_router, mount_authority_router
from app.db.database import ContractDatabase
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.approvals import ApprovalDecision, ApprovalRequest
from app.schemas.v1.common import AgentIdentity
from app.schemas.v1.contracts import ContractConstraints, ContractCreate
from app.services.approval_service import ApprovalService
from app.services.authority_service import AuthorityService
from app.services.contract_service import ContractService
from gateway.boundary import Authority

SECRET = "test-gateway-secret-never-print"


def _app(database: ContractDatabase, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("GATEWAY_SHARED_SECRET", SECRET)
    application = FastAPI()
    application.state.database = database
    application.include_router(create_authority_router())
    return TestClient(application)


def _contract(
    database: ContractDatabase,
    *,
    action: str = "get_deployments",
    requires_approval: bool = False,
    parameters: dict | None = None,
    max_executions: int = 1,
):
    payload = ContractCreate(
        agent=AgentIdentity(agent_id="authority-test-agent", agent_name="Test Agent"),
        requested_by="authority-test",
        action=ActionRequest(
            action=action,
            target="deployment/demo-app",
            namespace="demo",
            parameters=parameters or {},
        ),
        constraints=ContractConstraints(
            requires_approval=requires_approval,
            max_executions=max_executions,
            expires_in_seconds=900,
        ),
    )
    return ContractService(database).create_contract(payload)


def _approve(database: ContractDatabase, contract) -> None:
    ApprovalService(database).submit_approval(
        ApprovalRequest(
            contract_id=contract.contract_id,
            contract_version=contract.version,
            digest=contract.digest,
            decision=ApprovalDecision.APPROVE,
        ),
        reviewer_username="test-reviewer",
    )


def _claim(contract, *, action_id: str | None = None, tool="get_deployment", arguments=None):
    return {
        "action_id": action_id or f"claim-{uuid4()}",
        "contract_id": str(contract.contract_id),
        "contract_version": contract.version,
        "run_id": str(contract.contract_id),
        "policy_version": "read-v1",
        "tool": tool,
        "arguments": arguments or {"namespace": "demo", "name": "demo-app"},
    }


def test_authority_router_is_not_mounted_without_secret():
    application = FastAPI()
    assert mount_authority_router(application, None) is False
    assert not any(route.path.startswith("/internal/") for route in application.routes)


@pytest.mark.parametrize("headers", [{}, {"X-Gateway-Secret": "wrong-secret"}])
def test_authority_api_rejects_missing_or_wrong_secret(isolated_test_database, monkeypatch, headers):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    with _app(database, monkeypatch) as client:
        response = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers=headers,
        )
    assert response.status_code == 401
    assert SECRET not in response.text


def test_current_allow_contract_returns_gateway_authority(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    with _app(database, monkeypatch) as client:
        response = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
        claim = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=_claim(contract),
            headers={"X-Gateway-Secret": SECRET},
        )
    assert response.status_code == 200
    authority = Authority.model_validate_json(response.content)
    assert authority.confirmed is True
    assert authority.allowed_tools == ("get_deployment",)
    assert authority.deployment == "demo-app"
    assert claim.status_code == 200
    assert claim.json() == {"claimed": True}


def test_allow_requiring_approval_is_unconfirmed_and_claim_is_refused(
    isolated_test_database, monkeypatch
):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    with database.atomic_transaction() as conn:
        row = conn.execute(
            "SELECT constraints_json FROM contracts WHERE contract_id = ?",
            (str(contract.contract_id),),
        ).fetchone()
        constraints = json.loads(row[0])
        constraints["requires_approval"] = True
        conn.execute(
            "UPDATE contracts SET constraints_json = ? WHERE contract_id = ?",
            (
                json.dumps(constraints, sort_keys=True, separators=(",", ":")),
                str(contract.contract_id),
            ),
        )

    with _app(database, monkeypatch) as client:
        current = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
        claim = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=_claim(contract),
            headers={"X-Gateway-Secret": SECRET},
        )

    assert current.status_code == 200
    assert Authority.model_validate_json(current.content).confirmed is False
    assert claim.status_code == 409
    assert claim.json() == {"reason_code": "APPROVAL_REQUIRED"}


def test_review_contract_is_unconfirmed_until_matching_approval(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database, action="get_pod_logs", requires_approval=True)
    with _app(database, monkeypatch) as client:
        pending = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
        _approve(database, contract)
        approved = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
    assert pending.status_code == 409
    assert pending.json()["reason_code"] == "CONTRACT_INACTIVE"
    assert approved.status_code == 200
    assert Authority.model_validate_json(approved.content).confirmed is True


def test_active_review_without_approval_is_unconfirmed(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database, action="get_pod_logs", requires_approval=True)
    with database.atomic_transaction() as conn:
        conn.execute("UPDATE contracts SET status = 'ACTIVE' WHERE contract_id = ?", (str(contract.contract_id),))
    with _app(database, monkeypatch) as client:
        unapproved = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
    assert unapproved.status_code == 200
    assert Authority.model_validate_json(unapproved.content).confirmed is False


def test_stale_approval_digest_is_unconfirmed(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database, action="get_pod_logs", requires_approval=True)
    _approve(database, contract)
    with database._connection() as conn:
        conn.execute(
            "UPDATE approvals SET digest = ? WHERE contract_id = ?",
            ("sha256:" + "0" * 64, str(contract.contract_id)),
        )
    with _app(database, monkeypatch) as client:
        stale = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
    assert stale.status_code == 200
    assert Authority.model_validate_json(stale.content).confirmed is False


@pytest.mark.parametrize(
    ("status", "expected"),
    [("REVOKED", "CONTRACT_REVOKED"), ("EXPIRED", "CONTRACT_EXPIRED"), ("PENDING_APPROVAL", "CONTRACT_INACTIVE")],
)
def test_inactive_contracts_return_specific_conflict(isolated_test_database, monkeypatch, status, expected):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    with database.atomic_transaction() as conn:
        conn.execute("UPDATE contracts SET status = ? WHERE contract_id = ?", (status, str(contract.contract_id)))
    with _app(database, monkeypatch) as client:
        response = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
    assert response.status_code == 409
    assert response.json() == {"reason_code": expected}


def test_elapsed_contract_expiry_is_reported(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    past = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    earlier = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
    with database.atomic_transaction() as conn:
        conn.execute(
            "UPDATE contracts SET created_at = ?, expires_at = ? WHERE contract_id = ?",
            (earlier, past, str(contract.contract_id)),
        )
    with _app(database, monkeypatch) as client:
        response = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
    assert response.status_code == 409
    assert response.json() == {"reason_code": "CONTRACT_EXPIRED"}


def test_unknown_contract_is_not_found(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    with _app(database, monkeypatch) as client:
        response = client.get(
            f"/internal/v1/authority/{uuid4()}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
    assert response.status_code == 404
    assert response.json() == {"reason_code": "CONTRACT_NOT_FOUND"}


def test_claim_is_atomic_idempotent_and_does_not_consume_execution_limit(
    isolated_test_database, monkeypatch
):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database, max_executions=1)
    body = _claim(contract, action_id="stable-action-1")
    with _app(database, monkeypatch) as client:
        first = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=body,
            headers={"X-Gateway-Secret": SECRET},
        )
        duplicate = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=body,
            headers={"X-Gateway-Secret": SECRET},
        )
        second_action = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=_claim(contract, action_id="stable-action-2"),
            headers={"X-Gateway-Secret": SECRET},
        )
    assert first.status_code == 200 and first.json() == {"claimed": True}
    assert duplicate.status_code == 409
    assert duplicate.json() == {"reason_code": "ACTION_ALREADY_CLAIMED"}
    assert second_action.status_code == 200
    with database._connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM authority_claims").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM executions").fetchone()[0] == 0


def test_reused_action_id_with_different_arguments_is_rejected(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    body = _claim(contract, action_id="same-action")
    changed = _claim(
        contract,
        action_id="same-action",
        arguments={"namespace": "demo", "name": "other-app"},
    )
    with _app(database, monkeypatch) as client:
        first = client.post(f"/internal/v1/authority/{contract.contract_id}/claim", json=body, headers={"X-Gateway-Secret": SECRET})
        second = client.post(f"/internal/v1/authority/{contract.contract_id}/claim", json=changed, headers={"X-Gateway-Secret": SECRET})
    assert first.status_code == 200
    assert second.status_code == 409
    assert second.json() == {"reason_code": "ACTION_ID_REUSED"}


def test_twenty_concurrent_identical_claims_create_exactly_one_claim(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    body = _claim(contract, action_id="concurrent-claim")
    app = _app(database, monkeypatch)
    url = f"/internal/v1/authority/{contract.contract_id}/claim"

    def send_claim(_):
        return app.post(url, json=body, headers={"X-Gateway-Secret": SECRET}).status_code

    with app, ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(send_claim, range(20)))
    assert statuses.count(200) == 1
    assert statuses.count(409) == 19
    with database._connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM authority_claims").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE event_type LIKE 'AUTHORITY_CLAIM%'").fetchone()[0] == 20


@pytest.mark.parametrize(
    ("action", "requires_approval", "parameters", "tool", "arguments"),
    [
        (
            "scale_deployment", False, {"replicas": 2}, "scale_deployment",
            {"namespace": "demo", "name": "demo-app", "replicas": 2},
        ),
        (
            "restart_deployment", True, {}, "restart_deployment",
            {"namespace": "demo", "name": "demo-app"},
        ),
    ],
)
def test_write_claims_match_contract_and_are_recorded_as_write(
    isolated_test_database, monkeypatch, action, requires_approval, parameters, tool, arguments
):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(
        database, action=action, requires_approval=requires_approval,
        parameters=parameters,
    )
    if requires_approval:
        _approve(database, contract)
    body = _claim(contract, action_id=f"{action}-claim", tool=tool, arguments=arguments)
    with _app(database, monkeypatch) as client:
        current = client.get(
            f"/internal/v1/authority/{contract.contract_id}/current",
            headers={"X-Gateway-Secret": SECRET},
        )
        response = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=body,
            headers={"X-Gateway-Secret": SECRET},
        )
    assert current.status_code == 200
    assert tool in current.json()["allowed_tools"]
    assert current.json()["confirmed"] is True
    assert response.status_code == 200
    with database._connection() as conn:
        row = conn.execute(
            "SELECT kind FROM authority_claims WHERE action_id = ?",
            (body["action_id"],),
        ).fetchone()
    assert row["kind"] == "write"


def test_claim_scope_mismatch_fails_without_claim_row(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    body = _claim(contract, tool="read_logs", arguments={"namespace": "demo", "deployment": "demo-app", "tail_lines": 100})
    with _app(database, monkeypatch) as client:
        response = client.post(f"/internal/v1/authority/{contract.contract_id}/claim", json=body, headers={"X-Gateway-Secret": SECRET})
    assert response.status_code == 409
    assert response.json() == {"reason_code": "SCOPE_MISMATCH"}
    with database._connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM authority_claims").fetchone()[0] == 0


def test_review_claim_without_matching_approval_is_rejected(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database, action="get_pod_logs", requires_approval=True)
    with database.atomic_transaction() as conn:
        conn.execute("UPDATE contracts SET status = 'ACTIVE' WHERE contract_id = ?", (str(contract.contract_id),))
    body = _claim(
        contract,
        tool="read_logs",
        arguments={"namespace": "demo", "deployment": "demo-app", "tail_lines": 100},
    )
    with _app(database, monkeypatch) as client:
        response = client.post(f"/internal/v1/authority/{contract.contract_id}/claim", json=body, headers={"X-Gateway-Secret": SECRET})
    assert response.status_code == 409
    assert response.json() == {"reason_code": "APPROVAL_REQUIRED"}


def test_log_claim_rejects_boolean_tail_lines_under_strict_integer_semantics(
    isolated_test_database, monkeypatch
):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database, action="get_pod_logs")
    body = _claim(
        contract,
        tool="read_logs",
        arguments={"namespace": "demo", "deployment": "demo-app", "tail_lines": True},
    )
    with _app(database, monkeypatch) as client:
        response = client.post(
            f"/internal/v1/authority/{contract.contract_id}/claim",
            json=body,
            headers={"X-Gateway-Secret": SECRET},
        )
    assert response.status_code == 409
    assert response.json() == {"reason_code": "SCOPE_MISMATCH"}


def test_authority_claims_do_not_change_contract_execution_counts(isolated_test_database):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    contract = _contract(database)
    service = AuthorityService(database)
    from app.services.authority_service import GatewayClaimRequest

    for action_id in ("claim-a", "claim-b"):
        result = service.claim(
            contract.contract_id,
            GatewayClaimRequest.model_validate(_claim(contract, action_id=action_id)),
        )
        assert result is None
    with database.atomic_transaction() as conn:
        assert database.count_claimed_executions_in_tx(conn, contract.contract_id, contract.version) == 0
