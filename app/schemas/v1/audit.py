"""Audit logging schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.v1.approvals import ApprovalStatus
from app.schemas.v1.common import (
    ActionNameStr,
    BaseContractModel,
    IdentifierStr,
    NonEmptyStr,
    PolicyDecision,
    StrictPositiveInt,
)
from app.schemas.v1.contracts import ContractStatus
from app.schemas.v1.executions import ExecutionStatus


class AuditEventType(str, Enum):
    """Categories of security-relevant audit events recorded by AgentShield."""

    CONTRACT_CREATED = "CONTRACT_CREATED"
    CONTRACT_REVOKED = "CONTRACT_REVOKED"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    APPROVAL_FAILED = "APPROVAL_FAILED"
    MCP_ACTION_EVALUATED = "MCP_ACTION_EVALUATED"
    AUTH_LOGIN_SUCCEEDED = "AUTH_LOGIN_SUCCEEDED"
    AUTH_LOGIN_FAILED = "AUTH_LOGIN_FAILED"
    AUTH_REGISTERED = "AUTH_REGISTERED"
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    ADMIN_ROLE_CHANGED = "ADMIN_ROLE_CHANGED"
    EXECUTION_REQUESTED = "EXECUTION_REQUESTED"
    EXECUTION_STARTED = "EXECUTION_STARTED"
    EXECUTION_SUCCEEDED = "EXECUTION_SUCCEEDED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    EXECUTION_BLOCKED = "EXECUTION_BLOCKED"
    EXECUTION_UNKNOWN = "EXECUTION_UNKNOWN"
    EXECUTION_RECONCILED = "EXECUTION_RECONCILED"
    AUTHORITY_CLAIMED = "AUTHORITY_CLAIMED"
    AUTHORITY_CLAIM_REJECTED = "AUTHORITY_CLAIM_REJECTED"
    AGENT_PROPOSAL = "AGENT_PROPOSAL"
    PROPOSER_CREATED = "PROPOSER_CREATED"
    PROPOSER_ENABLED = "PROPOSER_ENABLED"
    PROPOSER_DISABLED = "PROPOSER_DISABLED"


class AuditLogEntry(BaseContractModel):
    """Immutable audit record for a security-relevant AgentShield operation."""

    event_id: UUID = Field(
        ...,
        description="Server-assigned unique audit event UUID.",
    )
    timestamp: AwareDatetime = Field(
        ...,
        description="Timezone-aware UTC timestamp when the event was recorded.",
    )
    event_type: AuditEventType = Field(
        ...,
        description="Category of the security-relevant event.",
    )
    agent_id: IdentifierStr = Field(
        ...,
        description="Identifier of the autonomous agent associated with the event.",
    )
    requested_by: IdentifierStr = Field(
        ...,
        description="Identifier of the requesting user, workflow, or service.",
    )
    contract_id: UUID | None = Field(
        default=None,
        description="UUID of the associated contract when applicable.",
    )
    contract_version: StrictPositiveInt | None = Field(
        default=None,
        description="Contract version associated with the event (>= 1).",
    )
    action_name: ActionNameStr | None = Field(
        default=None,
        description="Canonical action name evaluated by policy.",
    )
    decision: PolicyDecision | None = Field(
        default=None,
        description="Policy decision (ALLOW, REVIEW, or BLOCK).",
    )
    contract_status: ContractStatus | None = Field(
        default=None,
        description="Contract lifecycle status at the time of the event.",
    )
    approval_status: ApprovalStatus | None = Field(
        default=None,
        description="Optional approval workflow status when applicable.",
    )
    execution_status: ExecutionStatus | None = Field(
        default=None,
        description="Optional execution status when applicable.",
    )
    reason: NonEmptyStr = Field(
        ...,
        description="Safe, human-readable explanation of the event outcome.",
    )
    metadata: dict[str, Any] | None = Field(
        default=None,
        description="Optional non-sensitive structured metadata.",
    )


class AuditLogListResponse(BaseContractModel):
    """Paginated response envelope for querying audit log entries."""

    items: list[AuditLogEntry] = Field(
        ...,
        description="Matching audit log entries ordered newest-first.",
    )
    total: int = Field(
        ...,
        ge=0,
        description="Total number of matching audit log entries.",
    )
    limit: int = Field(
        ...,
        ge=1,
        description="Maximum number of entries returned per page.",
    )
    offset: int = Field(
        ...,
        ge=0,
        description="Number of entries skipped.",
    )
