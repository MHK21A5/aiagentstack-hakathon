"""Standard error response schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import AwareDatetime, Field

from app.schemas.v1.common import API_VERSION_V1, BaseContractModel, NonEmptyStr


class ErrorCode(str, Enum):
    """Machine-readable error codes shared across gateway, backend, and UI."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    POLICY_BLOCKED = "POLICY_BLOCKED"
    CONTRACT_NOT_FOUND = "CONTRACT_NOT_FOUND"
    AUDIT_EVENT_NOT_FOUND = "AUDIT_EVENT_NOT_FOUND"
    CONTRACT_EXPIRED = "CONTRACT_EXPIRED"
    CONTRACT_REVOKED = "CONTRACT_REVOKED"
    CONTRACT_NOT_ACTIVE = "CONTRACT_NOT_ACTIVE"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_CONFLICT = "APPROVAL_CONFLICT"
    DIGEST_MISMATCH = "DIGEST_MISMATCH"
    VERSION_MISMATCH = "VERSION_MISMATCH"
    EXECUTION_LIMIT_EXCEEDED = "EXECUTION_LIMIT_EXCEEDED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    SANDBOX_UNAVAILABLE = "SANDBOX_UNAVAILABLE"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ErrorDetail(BaseContractModel):
    """Structured error payload for both API errors and failed/blocked executions."""

    code: ErrorCode = Field(
        ...,
        description="Machine-readable error code.",
    )
    message: NonEmptyStr = Field(
        ...,
        description="Human-readable explanation of the error without sensitive data.",
    )
    field: str | None = Field(
        default=None,
        description="Optional dotted field path associated with a validation error.",
    )
    details: dict[str, Any] | None = Field(
        default=None,
        description="Optional non-sensitive structured diagnostic metadata.",
    )


class ErrorResponse(BaseContractModel):
    """Standard top-level HTTP error envelope for AgentShield API v1."""

    api_version: Literal["v1"] = Field(
        default=API_VERSION_V1,
        description="API contract version producing this error response.",
    )
    error: ErrorDetail = Field(
        ...,
        description="Structured error details.",
    )
    request_id: str | None = Field(
        default=None,
        description="Optional correlation identifier for tracing.",
    )
    timestamp: AwareDatetime = Field(
        ...,
        description="Timezone-aware UTC timestamp when the error occurred.",
    )
