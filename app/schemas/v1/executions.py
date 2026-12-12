"""Execution status and response schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.v1.common import BaseContractModel
from app.schemas.v1.errors import ErrorDetail


class ExecutionStatus(str, Enum):
    """Runtime execution state of an authorized contract (separate from approval state)."""

    NOT_STARTED = "NOT_STARTED"
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


class ExecutionRequest(BaseContractModel):
    """Request payload to execute an existing authorized contract."""

    contract_id: UUID = Field(
        ...,
        description="UUID of the contract to execute.",
    )
    objective: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
        description="Optional audit context; it never changes the contract-authorized action.",
    )


class ExecutionResponse(BaseContractModel):
    """Result envelope describing a single execution attempt for an active contract."""

    execution_id: UUID = Field(
        ...,
        description="Unique UUID identifying this execution attempt.",
    )
    contract_id: UUID = Field(
        ...,
        description="UUID of the contract authorizing this execution attempt.",
    )
    status: ExecutionStatus = Field(
        ...,
        description="Current execution status.",
    )
    result: dict[str, Any] | None = Field(
        default=None,
        description="Structured non-sensitive execution output when status is SUCCEEDED.",
    )
    error: ErrorDetail | None = Field(
        default=None,
        description="Structured error details when execution is FAILED, BLOCKED, or UNKNOWN.",
    )

    @model_validator(mode="after")
    def validate_execution_state_consistency(self) -> ExecutionResponse:
        """Keep result and error consistent with the reported ExecutionStatus."""
        if self.status == ExecutionStatus.SUCCEEDED and self.error is not None:
            raise ValueError("error must be null when execution status is SUCCEEDED.")

        if self.status in {ExecutionStatus.FAILED, ExecutionStatus.BLOCKED}:
            if self.error is None:
                raise ValueError(
                    f"error is required when execution status is {self.status.value}."
                )
            if self.result is not None:
                raise ValueError(
                    f"result must be null when execution status is {self.status.value}."
                )

        if self.status in {
            ExecutionStatus.NOT_STARTED,
            ExecutionStatus.PENDING,
            ExecutionStatus.RUNNING,
        }:
            if self.result is not None or self.error is not None:
                raise ValueError(
                    f"result and error must be null when execution status is {self.status.value}."
                )

        if self.status == ExecutionStatus.UNKNOWN and self.result is not None:
            raise ValueError("result must be null when execution status is UNKNOWN.")

        return self
