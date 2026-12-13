"""Strict request and response schemas for proposer registry and council APIs."""

from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, StrictStr, field_validator

from app.schemas.v1.common import BaseContractModel


ProviderKind = Literal["rules", "ollama", "openai_compat"]
ProposerStatus = Literal["consensus", "split", "no_proposal", "no_evidence"]
ProposalActionName = Literal["none", "scale_deployment", "restart_deployment"]
ProposalConfidence = Literal["low", "medium", "high"]

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
_PROVIDER_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class ProviderCatalogEntry(BaseContractModel):
    id: StrictStr = Field(min_length=1, max_length=64)
    kind: ProviderKind
    model: StrictStr = Field(min_length=1, max_length=128)
    key_configured: StrictBool


class ProposerCreateRequest(BaseContractModel):
    name: StrictStr = Field(min_length=1, max_length=64)
    provider_id: StrictStr = Field(min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        clean = value.strip()
        if not _NAME_PATTERN.fullmatch(clean):
            raise ValueError("name is invalid")
        return clean

    @field_validator("provider_id")
    @classmethod
    def validate_provider_id(cls, value: str) -> str:
        if not _PROVIDER_ID_PATTERN.fullmatch(value):
            raise ValueError("provider_id is invalid")
        return value


class ProposerEnabledRequest(BaseContractModel):
    enabled: StrictBool


class ProposerResponse(BaseContractModel):
    agent_id: UUID
    name: StrictStr
    provider_id: StrictStr
    enabled: StrictBool
    created_by: StrictStr
    created_at: AwareDatetime
    provider_kind: ProviderKind | None = None
    model: StrictStr | None = None


class ProposalBody(BaseContractModel):
    objective: StrictStr = Field(min_length=1, max_length=500)


class ProposalDecision(BaseContractModel):
    observation: StrictStr = Field(max_length=400)
    proposed_action: ProposalActionName
    replicas: int | None
    explanation: StrictStr = Field(max_length=400)
    confidence: ProposalConfidence


class CouncilMemberResponse(BaseContractModel):
    agent_id: StrictStr
    name: StrictStr
    provider_id: StrictStr
    model: StrictStr
    valid: StrictBool
    proposal: ProposalDecision | None = None
    reason_code: StrictStr | None = None


class EvidenceSummaryResponse(BaseContractModel):
    desired: int | None = None
    ready: int | None = None
    available: int | None = None
    updated: int | None = None
    image: StrictStr | None = None
    pods: list[dict[str, object]] = Field(default_factory=list, max_length=100)


class ProposalResponse(BaseContractModel):
    status: ProposerStatus
    reason_code: StrictStr | None = None
    members: list[CouncilMemberResponse]
    consensus_proposal: ProposalDecision | None = None
    review_hint: StrictBool
    evidence_summary: EvidenceSummaryResponse | None = None
