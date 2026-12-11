"""Schema validation tests for ApprovalRequest, ApprovalStatus, and ApprovalDecision."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas.approvals import ApprovalDecision, ApprovalRequest, ApprovalStatus

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _valid_approval_payload() -> dict:
    return json.loads((FIXTURES_DIR / "approval_request.json").read_text(encoding="utf-8"))


def test_approval_request_fixture_is_valid() -> None:
    model = ApprovalRequest.model_validate(_valid_approval_payload())
    assert model.contract_id == UUID("550e8400-e29b-41d4-a716-446655440000")
    assert model.contract_version == 1
    assert model.decision == ApprovalDecision.APPROVE


@pytest.mark.parametrize("decision", ["APPROVE", "REJECT"])
def test_approval_request_accepts_valid_decisions(decision: str) -> None:
    payload = _valid_approval_payload()
    payload["decision"] = decision
    model = ApprovalRequest.model_validate(payload)
    assert model.decision.value == decision


@pytest.mark.parametrize(
    "bad_decision",
    ["APPROVED", "REJECTED", "ALLOW", "MAYBE", "", "approve"],
)
def test_approval_request_rejects_invalid_decisions(bad_decision: str) -> None:
    payload = _valid_approval_payload()
    payload["decision"] = bad_decision

    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(payload)


@pytest.mark.parametrize(
    "missing_field",
    ["contract_id", "contract_version", "digest", "decision"],
)
def test_approval_request_rejects_missing_required_fields(missing_field: str) -> None:
    payload = _valid_approval_payload()
    del payload[missing_field]

    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(payload)


@pytest.mark.parametrize("bad_version", [0, -2, True, "1.0", "v1"])
def test_approval_request_rejects_invalid_contract_version(bad_version: object) -> None:
    payload = _valid_approval_payload()
    payload["contract_version"] = bad_version

    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(payload)


@pytest.mark.parametrize(
    "bad_digest",
    [
        "",
        "   ",
        "4f3c2b1a0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b",
        "sha256:short",
        "sha256:" + ("Z" * 64),
    ],
)
def test_approval_request_rejects_invalid_digest(bad_digest: str) -> None:
    payload = _valid_approval_payload()
    payload["digest"] = bad_digest

    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(payload)


def test_approval_request_rejects_unexpected_fields() -> None:
    payload = _valid_approval_payload()
    payload["approved_by"] = "spoofed-admin"

    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate(payload)


def test_approval_status_enum_values() -> None:
    expected = {"PENDING", "APPROVED", "REJECTED", "REVOKED", "EXPIRED"}
    assert {status.value for status in ApprovalStatus} == expected

    with pytest.raises(ValueError):
        ApprovalStatus("SUCCEEDED")
