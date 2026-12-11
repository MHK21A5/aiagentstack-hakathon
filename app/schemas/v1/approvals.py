"""Approval state and decision request schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.v1.common import BaseContractModel, DigestStr, StrictPositiveInt
from app.schemas.v1.contracts import ContractStatus


class ApprovalStatus(str, Enum):
    """Approval workflow state for a contract awaiting or having received human review."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class ApprovalDecision(str, Enum):
    """Permitted human reviewer decisions when submitting an approval action."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"


class ApprovalRequest(BaseContractModel):
    """Reviewer decision bound to an exact contract ID, version, and server digest."""

    contract_id: UUID = Field(
        ...,
        description="UUID of the contract being approved or rejected.",
    )
    contract_version: StrictPositiveInt = Field(
        ...,
        description="Exact positive integer version of the contract being reviewed (>= 1).",
    )
    digest: DigestStr = Field(
        ...,
        description="Exact server-issued contract digest that the reviewer inspected and attests to.",
    )
    decision: ApprovalDecision = Field(
        ...,
        description="Explicit approval decision: APPROVE or REJECT.",
    )


class ApprovalResponse(BaseContractModel):
    """Authoritative server record of an approval decision for a contract version."""

    approval_id: UUID = Field(
        ...,
        description="Server-assigned unique approval UUID.",
    )
    contract_id: UUID = Field(
        ...,
        description="UUID of the contract covered by this decision.",
    )
    contract_version: StrictPositiveInt = Field(
        ...,
        description="Exact positive integer version of the contract reviewed (>= 1).",
    )
    digest: DigestStr = Field(
        ...,
        description="Exact SHA-256 contract digest bound to this approval decision.",
    )
    decision: ApprovalDecision = Field(
        ...,
        description="Recorded reviewer decision: APPROVE or REJECT.",
    )
    approval_status: ApprovalStatus = Field(
        ...,
        description="Resulting approval workflow state (APPROVED or REJECTED).",
    )
    contract_status: ContractStatus = Field(
        ...,
        description="Resulting contract lifecycle status after applying the decision.",
    )
    created_at: AwareDatetime = Field(
        ...,
        description="Timezone-aware UTC timestamp when the approval record was created.",
    )
    decided_at: AwareDatetime = Field(
        ...,
        description="Timezone-aware UTC timestamp when the decision was recorded.",
    )

    @model_validator(mode="after")
    def validate_approval_invariants(self) -> ApprovalResponse:
        """Ensure approval decision, statuses, and timestamps remain consistent."""
        if self.decided_at < self.created_at:
            raise ValueError("decided_at must not be earlier than created_at.")

        if self.decision == ApprovalDecision.APPROVE:
            if self.approval_status != ApprovalStatus.APPROVED:
                raise ValueError("APPROVE decision must have APPROVED approval_status.")
            if self.contract_status != ContractStatus.ACTIVE:
                raise ValueError("APPROVE decision must transition contract_status to ACTIVE.")
        elif self.decision == ApprovalDecision.REJECT:
            if self.approval_status != ApprovalStatus.REJECTED:
                raise ValueError("REJECT decision must have REJECTED approval_status.")
            if self.contract_status != ContractStatus.REVOKED:
                raise ValueError("REJECT decision must transition contract_status to REVOKED.")

        return self
