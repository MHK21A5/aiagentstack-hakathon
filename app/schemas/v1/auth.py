"""Authentication and RBAC schemas for AgentShield API contract v1."""

from __future__ import annotations

from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.schemas.v1.common import BaseContractModel, IdentifierStr, NonEmptyStr


class UserRole(str, Enum):
    """Server-enforced RBAC roles."""

    AGENT = "AGENT"
    APPROVER = "APPROVER"
    ADMIN = "ADMIN"
    AUDITOR = "AUDITOR"


class UserRegisterRequest(BaseContractModel):
    """Public registration payload (always assigns AGENT role)."""

    username: IdentifierStr = Field(
        ...,
        description="Unique non-empty username.",
    )
    password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="Plaintext password (hashed with Argon2id; never stored).",
    )
    agent_id: IdentifierStr | None = Field(
        default=None,
        description="Optional bound agent_id for AGENT users.",
    )


class UserLoginRequest(BaseContractModel):
    """Login credentials payload."""

    username: IdentifierStr = Field(..., description="Registered username.")
    password: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="User password.",
    )


class UserResponse(BaseContractModel):
    """Public user representation (never includes password hashes)."""

    user_id: UUID = Field(..., description="Unique user UUID.")
    username: IdentifierStr = Field(..., description="Unique username.")
    role: UserRole = Field(..., description="Assigned RBAC role.")
    agent_id: IdentifierStr | None = Field(
        default=None,
        description="Bound agent identifier for AGENT accounts.",
    )
    is_active: bool = Field(..., description="Whether the account is active.")
    created_at: AwareDatetime = Field(..., description="UTC creation timestamp.")


class TokenResponse(BaseContractModel):
    """JWT access token response."""

    access_token: str = Field(
        ...,
        min_length=1,
        max_length=4096,
        description="Signed JWT access token.",
    )
    token_type: Literal["bearer"] = Field(default="bearer", description="Token type.")
    expires_in_seconds: int = Field(..., ge=1, description="Token lifetime in seconds.")
    user: UserResponse = Field(..., description="Authenticated user profile.")


class RoleUpdateRequest(BaseContractModel):
    """Admin-only role assignment payload."""

    role: UserRole = Field(..., description="New RBAC role to assign.")
    agent_id: IdentifierStr | None = Field(
        default=None,
        description="Optional agent_id binding.",
    )
