"""Contract lifecycle, constraint, and payload schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, StrictInt, model_validator

from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import (
    MAX_EXPIRES_IN_SECONDS,
    MIN_EXECUTIONS,
    MIN_EXPIRES_IN_SECONDS,
    AgentIdentity,
    BaseContractModel,
    DigestStr,
    IdentifierStr,
    PolicyDecision,
    StrictPositiveInt,
)

ExpiresInSecondsInt = Annotated[
    StrictInt,
    Field(
        ge=MIN_EXPIRES_IN_SECONDS,
        le=MAX_EXPIRES_IN_SECONDS,
        description=(
            f"Contract time-to-live in seconds ({MIN_EXPIRES_IN_SECONDS}..{MAX_EXPIRES_IN_SECONDS})."
        ),
    ),
]


class ContractStatus(str, Enum):
    """Lifecycle status of an action contract (separate from approval and execution state)."""

    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class ContractConstraints(BaseContractModel):
    """Execution bounds and approval requirements attached to a contract."""

    requires_approval: StrictBool = Field(
        ...,
        description="Whether human approval is requested/required prior to activation.",
    )
    max_executions: StrictPositiveInt = Field(
        ...,
        description=f"Maximum allowed executions under this contract (>= {MIN_EXECUTIONS}).",
    )
    expires_in_seconds: ExpiresInSecondsInt = Field(
        ...,
        description=(
            "Requested lifetime of the contract in seconds, bounded between "
            f"{MIN_EXPIRES_IN_SECONDS} and {MAX_EXPIRES_IN_SECONDS}."
        ),
    )


class ContractCreate(BaseContractModel):
    """Client/agent submission payload to propose a new action contract."""

    agent: AgentIdentity = Field(
        ...,
        description="Identity of the autonomous agent proposing the action.",
    )
    requested_by: IdentifierStr = Field(
        ...,
        description="Non-empty identifier of the user, workflow, or service initiating the request.",
    )
    action: ActionRequest = Field(
        ...,
        description="Explicit Kubernetes action and parameters to authorize.",
    )
    constraints: ContractConstraints = Field(
        ...,
        description="Execution limits and TTL requested for this contract.",
    )


class ContractResponse(BaseContractModel):
    """Authoritative server representation of a contract, its policy decision, and digest."""

    contract_id: UUID = Field(
        ...,
        description="Server-assigned unique contract UUID.",
    )
    version: StrictPositiveInt = Field(
        ...,
        description="Monotonic positive integer version of this contract instance (>= 1).",
    )
    status: ContractStatus = Field(
        ...,
        description="Current contract lifecycle status.",
    )
    agent: AgentIdentity = Field(
        ...,
        description="Identity of the agent bound to this contract.",
    )
    action: ActionRequest = Field(
        ...,
        description="Validated Kubernetes action specification.",
    )
    constraints: ContractConstraints = Field(
        ...,
        description="Effective constraints bound to this contract.",
    )
    policy_decision: PolicyDecision = Field(
        ...,
        description="Policy gateway evaluation result (ALLOW, REVIEW, or BLOCK).",
    )
    digest: DigestStr = Field(
        ...,
        description=(
            "Server-computed SHA-256 digest over canonical action, scope, constraints, and version."
        ),
    )
    created_at: AwareDatetime = Field(
        ...,
        description="Timezone-aware UTC timestamp when the contract was created.",
    )
    expires_at: AwareDatetime = Field(
        ...,
        description="Timezone-aware UTC timestamp when the contract expires.",
    )

    @model_validator(mode="after")
    def validate_contract_invariants(self) -> ContractResponse:
        """Enforce lifecycle and security invariants on contract responses."""
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be strictly later than created_at.")

        if self.policy_decision == PolicyDecision.BLOCK and self.status in {
            ContractStatus.ACTIVE,
            ContractStatus.PENDING_APPROVAL,
        }:
            raise ValueError(
                "Contracts with PolicyDecision.BLOCK cannot enter ACTIVE or PENDING_APPROVAL status."
            )

        return self
