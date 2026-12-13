"""Strict proposal and allowlisted monitor-evidence schemas."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    ValidationError,
    field_validator,
    model_validator,
)

from app.core.target import TARGET_DEPLOYMENT, TARGET_NAMESPACE


ProposalAction = Literal["none", "scale_deployment", "restart_deployment"]
Confidence = Literal["low", "medium", "high"]


def _strip_controls(value: str) -> str:
    return "".join(char for char in value if unicodedata.category(char) != "Cc")


class StrictProposalModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Proposal(StrictProposalModel):
    observation: StrictStr = Field(max_length=400)
    proposed_action: ProposalAction
    replicas: StrictInt | None
    explanation: StrictStr = Field(max_length=400)
    confidence: Confidence

    @field_validator("observation", "explanation")
    @classmethod
    def strip_control_characters(cls, value: str) -> str:
        return _strip_controls(value)

    @model_validator(mode="after")
    def validate_action_replicas(self) -> Proposal:
        if self.proposed_action == "scale_deployment":
            if self.replicas is None or not 1 <= self.replicas <= 3:
                raise ValueError("scale proposals require replicas from 1 through 3")
        elif self.replicas is not None:
            raise ValueError("non-scale proposals require replicas=null")
        return self


class ProposalRequest(StrictProposalModel):
    objective: StrictStr = Field(min_length=1, max_length=500)

    @field_validator("objective")
    @classmethod
    def strip_control_characters(cls, value: str) -> str:
        return _strip_controls(value).strip()


class PodEvidence(StrictProposalModel):
    phase: StrictStr = Field(max_length=32)
    restart_count: StrictInt = Field(ge=0)

    @field_validator("phase")
    @classmethod
    def strip_control_characters(cls, value: str) -> str:
        return _strip_controls(value)


class EvidenceSummary(StrictProposalModel):
    desired: StrictInt | None = Field(default=None, ge=0)
    ready: StrictInt | None = Field(default=None, ge=0)
    available: StrictInt | None = Field(default=None, ge=0)
    updated: StrictInt | None = Field(default=None, ge=0)
    image: StrictStr | None = Field(default=None, max_length=160)
    pods: list[PodEvidence] = Field(default_factory=list, max_length=100)


_SAFE_IMAGE_TAIL = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,99}(?::[A-Za-z0-9_][A-Za-z0-9_.+-]{0,39})?(?:@sha256:[a-fA-F0-9]{64})?$"
)


def sanitize_image_reference(value: object) -> str | None:
    """Keep only a safe image basename/tag/digest; omit registry and URL portions."""
    if not isinstance(value, str) or "\x00" in value or "://" in value:
        return None
    tail = value.rsplit("/", 1)[-1]
    return tail if _SAFE_IMAGE_TAIL.fullmatch(tail) else None


def validate_proposal(raw: object) -> Proposal:
    """Validate a provider object without coercion or leaking invalid content."""
    try:
        return Proposal.model_validate(raw, strict=True)
    except ValidationError:
        raise InvalidProposalOutput() from None


class InvalidProposalOutput(ValueError):
    """A fixed validation failure with no model-controlled text attached."""

    reason_code = "INVALID_MODEL_OUTPUT"

    def __init__(self) -> None:
        super().__init__(self.reason_code)


class NoEvidenceError(ValueError):
    """Safe denial marker for unusable monitor data."""

    def __init__(self, reason_code: str = "INVALID_EVIDENCE") -> None:
        allowed = {
            "GATEWAY_UNCONFIGURED",
            "GATEWAY_DENIED",
            "GATEWAY_UNAVAILABLE",
            "INVALID_GATEWAY_RESULT",
            "SCOPE_MISMATCH",
            "MONITOR_AUTHORITY_UNAVAILABLE",
            "INVALID_EVIDENCE",
        }
        self.reason_code = reason_code if reason_code in allowed else "INVALID_EVIDENCE"
        super().__init__(self.reason_code)


def build_evidence_summary(payload: object) -> EvidenceSummary:
    """Copy only approved monitor fields; reject non-real, wrong-scope or malformed data."""
    if not isinstance(payload, dict):
        raise NoEvidenceError()
    if payload.get("simulated") is True:
        raise NoEvidenceError("INVALID_EVIDENCE")
    if payload.get("decision") != "ALLOW":
        raise NoEvidenceError(payload.get("reason_code", "GATEWAY_DENIED"))
    if (
        payload.get("namespace") != TARGET_NAMESPACE
        or payload.get("deployment") != TARGET_DEPLOYMENT
    ):
        raise NoEvidenceError("SCOPE_MISMATCH")

    def count(key: str, *, required: bool) -> int | None:
        value = payload.get(key)
        if value is None and not required:
            return None
        if type(value) is not int or value < 0:
            raise NoEvidenceError()
        return value

    raw_pods = payload.get("pods")
    if not isinstance(raw_pods, list) or len(raw_pods) > 100:
        raise NoEvidenceError()
    pods: list[PodEvidence] = []
    allowed_phases = {"Running", "Succeeded", "Pending", "Failed", "Unknown"}
    for item in raw_pods:
        if not isinstance(item, dict):
            raise NoEvidenceError()
        phase = item.get("phase")
        restarts = item.get("restarts")
        if not isinstance(phase, str) or type(restarts) is not int or restarts < 0:
            raise NoEvidenceError()
        clean_phase = _strip_controls(phase)[:32]
        pods.append(
            PodEvidence(
                phase=clean_phase if clean_phase in allowed_phases else "Other",
                restart_count=restarts,
            )
        )

    return EvidenceSummary(
        desired=count("desired_replicas", required=True),
        ready=count("ready_replicas", required=True),
        available=count("available_replicas", required=True),
        updated=count("updated_replicas", required=False),
        image=sanitize_image_reference(payload.get("image")),
        pods=pods,
    )
