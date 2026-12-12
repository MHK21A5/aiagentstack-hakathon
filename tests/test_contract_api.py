"""Integration tests for Step 3 Contract Management API endpoints and SQLite persistence."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.db.database import ContractDatabase
from app.main import app
from app.schemas.v1.contracts import ContractCreate, ContractResponse
from app.schemas.v1.errors import ErrorCode, ErrorResponse
from app.utils.digest import compute_contract_digest
from tests.conftest import get_test_admin_headers

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _contract_create_payload(
    *,
    action_name: str = "scale_deployment",
    requires_approval: bool = True,
    expires_in_seconds: int = 900,
) -> dict:
    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = action_name
    payload["constraints"]["requires_approval"] = requires_approval
    payload["constraints"]["expires_in_seconds"] = expires_in_seconds
    return payload


def test_create_contract_generates_uuid_version_utc_timestamps_and_server_digest() -> None:
    payload = _contract_create_payload(action_name="scale_deployment", requires_approval=True)
    # Server binds requested_by to the authenticated user's username
    bound_payload = {**payload, "requested_by": "test-admin"}
    expected_digest = compute_contract_digest(ContractCreate.model_validate(bound_payload), version=1)

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        response = client.post("/api/v1/contracts", json=payload, headers=headers)

    assert response.status_code == 201
    body = response.json()
    validated = ContractResponse.model_validate(body)

    assert isinstance(validated.contract_id, UUID)
    assert validated.version == 1
    assert validated.status.value == "PENDING_APPROVAL"
    assert validated.policy_decision.value == "REVIEW"
    assert validated.digest == expected_digest
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", validated.digest)

    # UTC timestamps and exact TTL calculation
    assert validated.created_at.tzinfo == timezone.utc
    assert validated.expires_at.tzinfo == timezone.utc
    delta_seconds = (validated.expires_at - validated.created_at).total_seconds()
    assert delta_seconds == payload["constraints"]["expires_in_seconds"]

    # Internal DB columns like requested_by must not leak in ContractResponse
    assert "requested_by" not in body


def test_public_contract_api_rejects_reserved_monitor_principal() -> None:
    payload = _contract_create_payload(action_name="get_deployments", requires_approval=False)
    payload["agent"]["agent_id"] = "system:monitor"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/contracts",
            json=payload,
            headers=get_test_admin_headers(client),
        )
    assert response.status_code == 403


def test_create_contract_allow_and_block_policy_outcomes() -> None:
    allow_payload = _contract_create_payload(action_name="get_pods", requires_approval=False)
    block_payload = _contract_create_payload(action_name="delete_namespace", requires_approval=False)

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        allow_resp = client.post("/api/v1/contracts", json=allow_payload, headers=headers)
        block_resp = client.post("/api/v1/contracts", json=block_payload, headers=headers)

    assert allow_resp.status_code == 201
    allow_contract = ContractResponse.model_validate(allow_resp.json())
    assert allow_contract.policy_decision.value == "ALLOW"
    assert allow_contract.status.value == "ACTIVE"

    assert block_resp.status_code == 201
    block_contract = ContractResponse.model_validate(block_resp.json())
    assert block_contract.policy_decision.value == "BLOCK"
    assert block_contract.status.value == "REVOKED"
    assert block_contract.status.value not in {"ACTIVE", "PENDING_APPROVAL"}


def test_admin_can_revoke_active_contract() -> None:
    payload = _contract_create_payload(action_name="scale_deployment", requires_approval=False)
    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        created = client.post("/api/v1/contracts", json=payload, headers=headers)
        assert created.status_code == 201
        contract_id = created.json()["contract_id"]

        revoked = client.post(
            f"/api/v1/contracts/{contract_id}/revoke",
            headers=headers,
        )

    assert revoked.status_code == 200
    assert revoked.json()["status"] == "REVOKED"


def test_client_cannot_inject_digest_or_server_fields() -> None:
    payload = _contract_create_payload()
    payload["digest"] = "sha256:" + ("0" * 64)

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        response = client.post("/api/v1/contracts", json=payload, headers=headers)

    assert response.status_code == 422


def test_list_contracts_returns_empty_list_when_database_empty() -> None:
    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        response = client.get("/api/v1/contracts", headers=headers)

    assert response.status_code == 200
    assert response.json() == []


def test_list_and_get_contract_by_id_and_404_for_unknown() -> None:
    payload_one = _contract_create_payload(action_name="get_pods", requires_approval=False)
    payload_two = _contract_create_payload(action_name="scale_deployment", requires_approval=True)

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        created_one = client.post("/api/v1/contracts", json=payload_one, headers=headers).json()
        created_two = client.post("/api/v1/contracts", json=payload_two, headers=headers).json()

        list_resp = client.get("/api/v1/contracts", headers=headers)
        assert list_resp.status_code == 200
        listed = list_resp.json()
        assert len(listed) == 2
        listed_ids = {item["contract_id"] for item in listed}
        assert listed_ids == {created_one["contract_id"], created_two["contract_id"]}
        for item in listed:
            assert "requested_by" not in item

        get_resp = client.get(f"/api/v1/contracts/{created_one['contract_id']}", headers=headers)
        assert get_resp.status_code == 200
        assert get_resp.json() == created_one

        missing_id = str(uuid4())
        not_found_resp = client.get(f"/api/v1/contracts/{missing_id}", headers=headers)
        assert not_found_resp.status_code == 404
        error_body = ErrorResponse.model_validate(not_found_resp.json())
        assert error_body.error.code == ErrorCode.CONTRACT_NOT_FOUND
        assert error_body.error.details == {"contract_id": missing_id}


def test_contract_persists_across_database_reconnection(
    isolated_test_database: Path,
) -> None:
    payload = _contract_create_payload(
        action_name="scale_deployment",
        requires_approval=True,
        expires_in_seconds=1200,
    )

    with TestClient(app) as first_client:
        headers1 = get_test_admin_headers(first_client)
        create_resp = first_client.post("/api/v1/contracts", json=payload, headers=headers1)
        assert create_resp.status_code == 201
        created = create_resp.json()

    # Reconnect via a fresh TestClient lifecycle against the same SQLite file
    with TestClient(app) as second_client:
        headers2 = get_test_admin_headers(second_client)
        get_resp = second_client.get(f"/api/v1/contracts/{created['contract_id']}", headers=headers2)
        assert get_resp.status_code == 200
        fetched = ContractResponse.model_validate(get_resp.json())

    # Also verify direct ContractDatabase reconnection reconstructs nested models accurately
    reopened_db = ContractDatabase(db_path=isolated_test_database)
    reopened = reopened_db.get_contract(UUID(created["contract_id"]))
    assert reopened is not None
    assert reopened == fetched
    assert reopened.agent.agent_id == payload["agent"]["agent_id"]
    assert reopened.agent.agent_name == payload["agent"]["agent_name"]
    assert reopened.action.action == "scale_deployment"
    assert reopened.action.target == "deployment/demo-app"
    assert reopened.action.namespace == "demo"
    assert reopened.action.parameters == payload["action"]["parameters"]
    assert reopened.constraints.requires_approval is True
    assert reopened.constraints.max_executions == 1
    assert reopened.constraints.expires_in_seconds == 1200
    assert isinstance(reopened.created_at, datetime)
