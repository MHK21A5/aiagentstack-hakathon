"""Shared v1 primitives, base models, and validation types for AgentShield."""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

API_VERSION_V1: Literal["v1"] = "v1"

MIN_EXPIRES_IN_SECONDS = 1
MAX_EXPIRES_IN_SECONDS = 1_800  # 30 minutes
MIN_EXECUTIONS = 1


StrictPositiveInt = Annotated[
    StrictInt,
    Field(ge=1, description="Positive integer (>= 1)."),
]

NonEmptyStr = Annotated[
    str,
    Field(
        min_length=1,
        max_length=256,
        description="Non-empty string.",
    ),
]

IdentifierStr = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$",
        description="Non-empty identifier without whitespace.",
    ),
]

AgentNameStr = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        description="Non-empty human-readable agent name.",
    ),
]

ActionNameStr = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z][A-Za-z0-9._:-]*$",
        description="Non-empty action identifier (for example, 'scale_deployment').",
    ),
]

ResourceTargetStr = Annotated[
    str,
    Field(
        min_length=1,
        max_length=253,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$",
        description="Non-empty Kubernetes resource target name or kind/name.",
    ),
]

K8sNamespaceStr = Annotated[
    str,
    Field(
        min_length=1,
        max_length=63,
        pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$",
        description="Valid Kubernetes DNS-label namespace name.",
    ),
]

DigestStr = Annotated[
    str,
    Field(
        pattern=r"^sha256:[0-9a-f]{64}$",
        description="Server-computed SHA-256 contract digest prefixed with 'sha256:'.",
    ),
]


class PolicyDecision(str, Enum):
    """Policy engine evaluation outcome for a requested contract."""

    ALLOW = "ALLOW"
    REVIEW = "REVIEW"
    BLOCK = "BLOCK"


class BaseContractModel(BaseModel):
    """Base Pydantic v2 model enforcing strict contract boundaries."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class AgentIdentity(BaseContractModel):
    """Identity metadata for the autonomous AI agent requesting an action."""

    agent_id: IdentifierStr = Field(
        ...,
        description="Unique, non-empty identifier of the autonomous agent.",
    )
    agent_name: AgentNameStr = Field(
        ...,
        description="Human-readable display name of the agent.",
    )
