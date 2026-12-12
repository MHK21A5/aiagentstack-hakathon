"""Integration and security tests for Step 4 Approval Management API."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.database import ContractDatabase
from app.main import app
from app.schemas.v1.approvals import ApprovalResponse, ApprovalStatus
from app.schemas.v1.contracts import ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorCode, ErrorResponse
from tests.conftest import get_test_admin_headers

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _create_contract(
    client: TestClient,
    *,
    action_name: str = "scale_deployment",
    requires_approval: bool = True,
    expires_in_seconds: int = 900,
) -> ContractResponse:
    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = action_name
    payload["constraints"]["requires_approval"] = requires_approval
    payload["constraints"]["expires_in_seconds"] = expires_in_seconds
    resp = client.post("/api/v1/contracts", json=payload)
    assert resp.status_code == 201
    return ContractResponse.model_validate(resp.json())


def _count_approvals(db_path: Path) -> int:
    conn = sqlite3.connect(db_path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0])
    finally:
        conn.close()


def test_pending_approval_list_returns_review_contracts_for_admin(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        pending = _create_contract(client, action_name="scale_deployment", requires_approval=True)
        _create_contract(client, action_name="get_deployments", requires_approval=False)

        response = client.get("/api/v1/approvals")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0] == {
        "id": str(pending.contract_id),
        "tool": pending.action.action,
        "normalizedArgs": {
            "namespace": pending.action.namespace,
            "target": pending.action.target,
            **pending.action.parameters,
        },
        "riskText": "This contract requires human review before execution.",
        "deadline": pending.expires_at.isoformat(),
        "action_digest": pending.digest,
        "version": pending.version,
        "state": "REVIEW",
        "decision": "REVIEW",
    }


def test_approve_pending_contract_succeeds_and_transitions_to_active(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client, action_name="scale_deployment", requires_approval=True)
        assert contract.status == ContractStatus.PENDING_APPROVAL

        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )

        assert resp.status_code == 201
        approval = ApprovalResponse.model_validate(resp.json())
        assert isinstance(approval.approval_id, UUID)
        assert approval.contract_id == contract.contract_id
        assert approval.contract_version == contract.version
        assert approval.digest == contract.digest
        assert approval.approval_status == ApprovalStatus.APPROVED
        assert approval.contract_status == ContractStatus.ACTIVE
        assert approval.created_at.tzinfo == timezone.utc
        assert approval.decided_at.tzinfo == timezone.utc

        # Verify contract transitioned to ACTIVE
        contract_resp = client.get(f"/api/v1/contracts/{contract.contract_id}")
        assert contract_resp.status_code == 200
        updated_contract = ContractResponse.model_validate(contract_resp.json())
        assert updated_contract.status == ContractStatus.ACTIVE

    # Verify persistence after database reconnection
    reopened = ContractDatabase(db_path=isolated_test_database)
    persisted_approval = reopened.get_approval(approval.approval_id)
    assert persisted_approval == approval
    assert reopened.get_approval_for_contract(contract.contract_id, contract.version) == approval


def test_reject_pending_contract_succeeds_and_transitions_to_revoked(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client, action_name="scale_deployment", requires_approval=True)

        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "REJECT",
            },
        )

        assert resp.status_code == 201
        approval = ApprovalResponse.model_validate(resp.json())
        assert approval.approval_status == ApprovalStatus.REJECTED
        assert approval.contract_status == ContractStatus.REVOKED

        contract_resp = client.get(f"/api/v1/contracts/{contract.contract_id}")
        assert ContractResponse.model_validate(contract_resp.json()).status == ContractStatus.REVOKED

    reopened = ContractDatabase(db_path=isolated_test_database)
    assert reopened.get_approval(approval.approval_id) == approval


def test_approval_rejects_unknown_contract_with_404(isolated_test_database: Path) -> None:
    missing_id = str(uuid4())
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": missing_id,
                "contract_version": 1,
                "digest": "sha256:" + ("a" * 64),
                "decision": "APPROVE",
            },
        )

    assert resp.status_code == 404
    err = ErrorResponse.model_validate(resp.json())
    assert err.error.code == ErrorCode.CONTRACT_NOT_FOUND
    assert _count_approvals(isolated_test_database) == 0


def test_approval_rejects_non_pending_contracts_without_modification(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        allow_contract = _create_contract(client, action_name="get_pods", requires_approval=False)
        block_contract = _create_contract(
            client,
            action_name="delete_namespace",
            requires_approval=False,
        )

        # ALLOW -> already ACTIVE
        resp_allow = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(allow_contract.contract_id),
                "contract_version": allow_contract.version,
                "digest": allow_contract.digest,
                "decision": "APPROVE",
            },
        )
        assert resp_allow.status_code == 409
        assert ErrorResponse.model_validate(resp_allow.json()).error.code == ErrorCode.APPROVAL_CONFLICT

        # BLOCK -> REVOKED
        resp_block = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(block_contract.contract_id),
                "contract_version": block_contract.version,
                "digest": block_contract.digest,
                "decision": "APPROVE",
            },
        )
        assert resp_block.status_code == 409
        assert ErrorResponse.model_validate(resp_block.json()).error.code == ErrorCode.CONTRACT_REVOKED

    assert _count_approvals(isolated_test_database) == 0


def test_approval_rejects_incorrect_digest_without_modifying_contract(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client)
        wrong_digest = "sha256:" + ("0" * 64)
        assert wrong_digest != contract.digest

        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": wrong_digest,
                "decision": "APPROVE",
            },
        )

        assert resp.status_code == 409
        err = ErrorResponse.model_validate(resp.json())
        assert err.error.code == ErrorCode.DIGEST_MISMATCH
        assert err.error.field == "digest"

        still_pending = ContractResponse.model_validate(
            client.get(f"/api/v1/contracts/{contract.contract_id}").json()
        )
        assert still_pending.status == ContractStatus.PENDING_APPROVAL

    assert _count_approvals(isolated_test_database) == 0


def test_approval_rejects_incorrect_contract_version_without_modifying_contract(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client)

        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version + 1,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )

        assert resp.status_code == 409
        err = ErrorResponse.model_validate(resp.json())
        assert err.error.code == ErrorCode.VERSION_MISMATCH
        assert err.error.field == "contract_version"

        still_pending = ContractResponse.model_validate(
            client.get(f"/api/v1/contracts/{contract.contract_id}").json()
        )
        assert still_pending.status == ContractStatus.PENDING_APPROVAL

    assert _count_approvals(isolated_test_database) == 0


def test_approval_rejects_expired_contract_and_transitions_to_expired(
    isolated_test_database: Path,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client)

        # Force created_at and expires_at into the past while preserving created_at < expires_at
        past_created = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        past_expires = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        conn = sqlite3.connect(isolated_test_database)
        try:
            with conn:
                conn.execute(
                    "UPDATE contracts SET created_at = ?, expires_at = ? WHERE contract_id = ?",
                    (past_created, past_expires, str(contract.contract_id)),
                )
        finally:
            conn.close()

        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )

        assert resp.status_code == 409
        err = ErrorResponse.model_validate(resp.json())
        assert err.error.code == ErrorCode.CONTRACT_EXPIRED

        expired_contract = ContractResponse.model_validate(
            client.get(f"/api/v1/contracts/{contract.contract_id}").json()
        )
        assert expired_contract.status == ContractStatus.EXPIRED

    assert _count_approvals(isolated_test_database) == 0


@pytest.mark.parametrize("second_decision", ["APPROVE", "REJECT"])
def test_duplicate_approval_request_is_rejected_without_overwriting(
    isolated_test_database: Path,
    second_decision: str,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client)

        first = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )
        assert first.status_code == 201

        second = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": second_decision,
            },
        )
        assert second.status_code == 409
        err = ErrorResponse.model_validate(second.json())
        assert err.error.code == ErrorCode.APPROVAL_CONFLICT

        contract_after = ContractResponse.model_validate(
            client.get(f"/api/v1/contracts/{contract.contract_id}").json()
        )
        assert contract_after.status == ContractStatus.ACTIVE

    assert _count_approvals(isolated_test_database) == 1


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"contract_id": str(uuid4()), "contract_version": 1, "digest": "sha256:" + ("a" * 64), "decision": "APPROVED"},
        {"contract_id": str(uuid4()), "contract_version": 1, "digest": "sha256:" + ("a" * 64), "decision": "MAYBE"},
        {"contract_id": "not-a-uuid", "contract_version": 1, "digest": "sha256:" + ("a" * 64), "decision": "APPROVE"},
        {"contract_id": str(uuid4()), "contract_version": 1, "digest": "bad-digest", "decision": "APPROVE"},
        {"contract_id": str(uuid4()), "contract_version": 1, "digest": "sha256:" + ("a" * 64)},
        {
            "contract_id": str(uuid4()),
            "contract_version": 1,
            "digest": "sha256:" + ("a" * 64),
            "decision": "APPROVE",
            "extra_field": "forbidden",
        },
    ],
)
def test_approval_rejects_invalid_decision_and_malformed_requests(bad_payload: dict) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        resp = client.post("/api/v1/approvals", json=bad_payload)

    assert resp.status_code == 422


def test_database_transaction_rolls_back_on_contract_update_failure(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(app) as client:
        client.headers.update(get_test_admin_headers(client))
        contract = _create_contract(client)
        database: ContractDatabase = app.state.database

        def _failing_update(*_args: object, **_kwargs: object) -> int:
            return 0

        monkeypatch.setattr(database, "update_contract_status_in_tx", _failing_update)

        resp = client.post(
            "/api/v1/approvals",
            json={
                "contract_id": str(contract.contract_id),
                "contract_version": contract.version,
                "digest": contract.digest,
                "decision": "APPROVE",
            },
        )
        assert resp.status_code == 409

    # Both tables must remain untouched after rollback
    assert _count_approvals(isolated_test_database) == 0
    reopened = ContractDatabase(db_path=isolated_test_database)
    persisted = reopened.get_contract(contract.contract_id)
    assert persisted is not None
    assert persisted.status == ContractStatus.PENDING_APPROVAL
