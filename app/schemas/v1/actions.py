"""Action request schemas for AgentShield API contract v1."""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator

from app.schemas.v1.common import (
    ActionNameStr,
    BaseContractModel,
    K8sNamespaceStr,
    ResourceTargetStr,
)


class ActionRequest(BaseContractModel):
    """Explicit description of a Kubernetes action requested by an AI agent."""

    action: ActionNameStr = Field(
        ...,
        description="Canonical operation identifier (for example, 'scale_deployment' or 'get_pods').",
    )
    target: ResourceTargetStr = Field(
        ...,
        description="Target Kubernetes resource identifier (for example, 'deployment/api-gateway').",
    )
    namespace: K8sNamespaceStr = Field(
        ...,
        description="Target Kubernetes namespace following RFC 1123 DNS-label rules.",
    )
    parameters: dict[str, Any] = Field(
        ...,
        description="Explicit structured parameters for the action; must not contain secrets or credentials.",
    )

    @field_validator("parameters")
    @classmethod
    def validate_parameter_keys(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Ensure all parameter keys are non-empty strings."""
        for key in value:
            if not isinstance(key, str) or not key.strip():
                raise ValueError("All parameter keys must be non-empty strings.")
        return value
