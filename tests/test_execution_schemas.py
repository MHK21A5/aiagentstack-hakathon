"""Schema validation tests for ExecutionResponse, ExecutionStatus, and ErrorResponse."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas.errors import ErrorCode, ErrorDetail, ErrorResponse
from app.schemas.executions import ExecutionResponse, ExecutionStatus

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
EXECUTION_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
CONTRACT_ID = "550e8400-e29b-41d4-a716-446655440000"


def _valid_execution_payload() -> dict:
    return json.loads((FIXTURES_DIR / "execution_response.json").read_text(encoding="utf-8"))


def test_execution_response_fixture_is_valid() -> None:
    model = ExecutionResponse.model_validate(_valid_execution_payload())
    assert model.execution_id == UUID(EXECUTION_ID)
    assert model.contract_id == UUID(CONTRACT_ID)
    assert model.status == ExecutionStatus.SUCCEEDED
    assert model.result is not None
    assert model.error is None


def test_execution_status_enum_values() -> None:
    expected = {
        "NOT_STARTED",
        "PENDING",
        "RUNNING",
        "SUCCEEDED",
        "FAILED",
        "BLOCKED",
        "UNKNOWN",
    }
    assert {status.value for status in ExecutionStatus} == expected

    payload = _valid_execution_payload()
    payload["status"] = "APPROVED"
    with pytest.raises(ValidationError):
        ExecutionResponse.model_validate(payload)


@pytest.mark.parametrize("missing_field", ["execution_id", "contract_id", "status"])
def test_execution_response_rejects_missing_required_fields(missing_field: str) -> None:
    payload = _valid_execution_payload()
    del payload[missing_field]

    with pytest.raises(ValidationError):
        ExecutionResponse.model_validate(payload)


def test_execution_response_rejects_unexpected_fields() -> None:
    payload = _valid_execution_payload()
    payload["kubeconfig"] = "secret-data"

    with pytest.raises(ValidationError):
        ExecutionResponse.model_validate(payload)


def test_execution_response_failed_and_blocked_require_error_and_null_result() -> None:
    for status in (ExecutionStatus.FAILED, ExecutionStatus.BLOCKED):
        code = (
            ErrorCode.EXECUTION_FAILED
            if status == ExecutionStatus.FAILED
            else ErrorCode.POLICY_BLOCKED
        )
        valid = ExecutionResponse(
            execution_id=UUID(EXECUTION_ID),
            contract_id=UUID(CONTRACT_ID),
            status=status,
            result=None,
            error=ErrorDetail(code=code, message="Execution halted safely."),
        )
        assert valid.status == status

        with pytest.raises(ValidationError):
            ExecutionResponse(
                execution_id=UUID(EXECUTION_ID),
                contract_id=UUID(CONTRACT_ID),
                status=status,
                result=None,
                error=None,
            )

        with pytest.raises(ValidationError):
            ExecutionResponse(
                execution_id=UUID(EXECUTION_ID),
                contract_id=UUID(CONTRACT_ID),
                status=status,
                result={"partial": True},
                error=ErrorDetail(code=code, message="Execution halted safely."),
            )


def test_execution_response_succeeded_cannot_have_error() -> None:
    with pytest.raises(ValidationError):
        ExecutionResponse(
            execution_id=UUID(EXECUTION_ID),
            contract_id=UUID(CONTRACT_ID),
            status=ExecutionStatus.SUCCEEDED,
            result={"ok": True},
            error=ErrorDetail(code=ErrorCode.INTERNAL_ERROR, message="Unexpected error"),
        )


@pytest.mark.parametrize(
    "in_flight_status",
    [
        ExecutionStatus.NOT_STARTED,
        ExecutionStatus.PENDING,
        ExecutionStatus.RUNNING,
    ],
)
def test_execution_response_in_flight_states_disallow_result_and_error(
    in_flight_status: ExecutionStatus,
) -> None:
    valid = ExecutionResponse(
        execution_id=UUID(EXECUTION_ID),
        contract_id=UUID(CONTRACT_ID),
        status=in_flight_status,
        result=None,
        error=None,
    )
    assert valid.status == in_flight_status

    with pytest.raises(ValidationError):
        ExecutionResponse(
            execution_id=UUID(EXECUTION_ID),
            contract_id=UUID(CONTRACT_ID),
            status=in_flight_status,
            result={"unexpected": 1},
            error=None,
        )


def test_standard_error_response_validation() -> None:
    err = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.DIGEST_MISMATCH,
            message="Submitted approval digest does not match contract digest.",
            field="digest",
            details={"contract_id": CONTRACT_ID},
        ),
        request_id="req-001",
        timestamp=datetime(2026, 12, 11, 20, 5, 0, tzinfo=timezone.utc),
    )
    assert err.api_version == "v1"
    assert err.error.code == ErrorCode.DIGEST_MISMATCH

    with pytest.raises(ValidationError):
        ErrorResponse.model_validate(
            {
                "api_version": "v2",
                "error": {"code": "INTERNAL_ERROR", "message": "boom"},
                "timestamp": "2026-12-11T20:05:00Z",
            }
        )

    with pytest.raises(ValidationError):
        ErrorResponse.model_validate(
            {
                "error": {"code": "UNKNOWN_CODE", "message": "boom"},
                "timestamp": "2026-12-11T20:05:00Z",
            }
        )

    with pytest.raises(ValidationError):
        ErrorResponse.model_validate(
            {
                "error": {"code": "INTERNAL_ERROR", "message": "   "},
                "timestamp": "2026-12-11T20:05:00Z",
                "extra_key": True,
            }
        )
