"""Schema validation tests for ContractCreate, ContractResponse, Constraints, and Enums."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas.common import AgentIdentity, PolicyDecision
from app.schemas.contracts import (
    ContractConstraints,
    ContractCreate,
    ContractResponse,
    ContractStatus,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
VALID_DIGEST = "sha256:" + ("a" * 64)


def _valid_contract_create_payload() -> dict:
    return json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))


def _valid_contract_response_payload() -> dict:
    return json.loads((FIXTURES_DIR / "contract_response.json").read_text(encoding="utf-8"))


def test_contract_fixtures_are_valid() -> None:
    create_model = ContractCreate.model_validate(_valid_contract_create_payload())
    response_model = ContractResponse.model_validate(_valid_contract_response_payload())

    assert create_model.agent.agent_id == "agent-k8s-remediator-01"
    assert response_model.contract_id == UUID("550e8400-e29b-41d4-a716-446655440000")
    assert response_model.version == 1
    assert response_model.status == ContractStatus.PENDING_APPROVAL
    assert response_model.policy_decision == PolicyDecision.REVIEW


@pytest.mark.parametrize(
    "missing_field",
    ["agent", "requested_by", "action", "constraints"],
)
def test_contract_create_rejects_missing_required_fields(missing_field: str) -> None:
    payload = _valid_contract_create_payload()
    del payload[missing_field]

    with pytest.raises(ValidationError):
        ContractCreate.model_validate(payload)


@pytest.mark.parametrize(
    ("agent_id", "agent_name"),
    [
        ("", "Agent"),
        ("   ", "Agent"),
        ("bad id", "Agent"),
        ("agent-1", ""),
        ("agent-1", "   "),
    ],
)
def test_agent_identity_rejects_empty_or_invalid_identifiers(
    agent_id: str,
    agent_name: str,
) -> None:
    with pytest.raises(ValidationError):
        AgentIdentity(agent_id=agent_id, agent_name=agent_name)


@pytest.mark.parametrize("bad_requester", ["", "   ", "alice smith"])
def test_contract_create_rejects_invalid_requested_by(bad_requester: str) -> None:
    payload = _valid_contract_create_payload()
    payload["requested_by"] = bad_requester

    with pytest.raises(ValidationError):
        ContractCreate.model_validate(payload)


@pytest.mark.parametrize("valid_ttl", [1, 60, 900, 86_400])
def test_contract_constraints_accepts_valid_expiration_bounds(valid_ttl: int) -> None:
    model = ContractConstraints(
        requires_approval=True,
        max_executions=1,
        expires_in_seconds=valid_ttl,
    )
    assert model.expires_in_seconds == valid_ttl


@pytest.mark.parametrize("bad_ttl", [0, -1, -300, 86_401, True, "300"])
def test_contract_constraints_rejects_invalid_expiration_values(bad_ttl: object) -> None:
    with pytest.raises(ValidationError):
        ContractConstraints(
            requires_approval=True,
            max_executions=1,
            expires_in_seconds=bad_ttl,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("bad_max_executions", [0, -1, -10, True, "2"])
def test_contract_constraints_rejects_invalid_execution_limits(
    bad_max_executions: object,
) -> None:
    with pytest.raises(ValidationError):
        ContractConstraints(
            requires_approval=False,
            max_executions=bad_max_executions,  # type: ignore[arg-type]
            expires_in_seconds=300,
        )


def test_contract_constraints_rejects_non_bool_requires_approval() -> None:
    with pytest.raises(ValidationError):
        ContractConstraints(
            requires_approval=1,  # type: ignore[arg-type]
            max_executions=1,
            expires_in_seconds=300,
        )


def test_contract_create_rejects_unexpected_fields_including_client_digest() -> None:
    payload = _valid_contract_create_payload()
    payload["digest"] = VALID_DIGEST

    with pytest.raises(ValidationError):
        ContractCreate.model_validate(payload)

    payload = _valid_contract_create_payload()
    payload["policy_decision"] = "ALLOW"

    with pytest.raises(ValidationError):
        ContractCreate.model_validate(payload)


@pytest.mark.parametrize("bad_version", [0, -1, True, "v1"])
def test_contract_response_rejects_invalid_version(bad_version: object) -> None:
    payload = _valid_contract_response_payload()
    payload["version"] = bad_version

    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)


@pytest.mark.parametrize(
    "bad_digest",
    [
        "",
        "a" * 64,
        "md5:" + ("a" * 64),
        "sha256:" + ("A" * 64),
        "sha256:" + ("a" * 63),
        "sha256:" + ("g" * 64),
    ],
)
def test_contract_response_rejects_invalid_digest(bad_digest: str) -> None:
    payload = _valid_contract_response_payload()
    payload["digest"] = bad_digest

    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)


def test_contract_response_rejects_naive_or_inverted_timestamps() -> None:
    payload = _valid_contract_response_payload()
    payload["expires_at"] = payload["created_at"]

    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)

    payload = _valid_contract_response_payload()
    payload["created_at"] = datetime(2026, 12, 11, 20, 0, 0).isoformat()
    payload["expires_at"] = datetime(2026, 12, 11, 20, 15, 0, tzinfo=timezone.utc).isoformat()

    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)


@pytest.mark.parametrize(
    "forbidden_status",
    [ContractStatus.ACTIVE.value, ContractStatus.PENDING_APPROVAL.value],
)
def test_block_policy_decision_cannot_become_executable_or_pending_approval(
    forbidden_status: str,
) -> None:
    payload = _valid_contract_response_payload()
    payload["policy_decision"] = PolicyDecision.BLOCK.value
    payload["status"] = forbidden_status

    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)


def test_block_policy_decision_allowed_with_revoked_status() -> None:
    payload = _valid_contract_response_payload()
    payload["policy_decision"] = PolicyDecision.BLOCK.value
    payload["status"] = ContractStatus.REVOKED.value

    model = ContractResponse.model_validate(payload)
    assert model.policy_decision == PolicyDecision.BLOCK
    assert model.status == ContractStatus.REVOKED


def test_contract_enums_valid_and_invalid_values() -> None:
    for decision in ("ALLOW", "REVIEW", "BLOCK"):
        assert PolicyDecision(decision).value == decision

    for status in ("DRAFT", "PENDING_APPROVAL", "ACTIVE", "REVOKED", "EXPIRED"):
        assert ContractStatus(status).value == status

    payload = _valid_contract_response_payload()
    payload["policy_decision"] = "PERMIT"
    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)

    payload = _valid_contract_response_payload()
    payload["status"] = "RUNNING"
    with pytest.raises(ValidationError):
        ContractResponse.model_validate(payload)
