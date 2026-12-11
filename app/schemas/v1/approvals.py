"""Approval state and decision request schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from uuid import UUID

from pydantic import Field

from app.schemas.v1.common import BaseContractModel, DigestStr, StrictPositiveInt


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
