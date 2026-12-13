"""Advisory proposal endpoint. It never creates authority or dispatches actions."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import get_contract_database, require_roles
from app.api.v1.cluster import read_monitor_status_payload
from app.db.database import ContractDatabase
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.proposers import (
    CouncilMemberResponse,
    EvidenceSummaryResponse,
    ProposalDecision,
    ProposalResponse,
)
from app.services.audit_service import AuditService
from app.services.proposers.config import ProviderConfig
from app.services.proposers.council import CouncilVote, aggregate_votes
from app.services.proposers.providers import ProposalProvider, ProviderFailure, create_proposer
from app.services.proposers.validation import (
    EvidenceSummary,
    InvalidProposalOutput,
    NoEvidenceError,
    ProposalRequest,
    build_evidence_summary,
    validate_proposal,
)

router = APIRouter(prefix="/agent", tags=["Agent Proposals"])
COUNCIL_MAX_CONCURRENCY = 4
COUNCIL_DEADLINE_SECONDS = 30.0
RATE_LIMIT_SECONDS = 5.0
_clock = time.time


@dataclass(frozen=True)
class _Member:
    agent_id: str
    name: str
    provider_id: str
    model: str
    config: Any | None


def _members(database: ContractDatabase, settings: Any) -> list[_Member]:
    provider_by_id = {provider.id: provider for provider in settings.providers}
    members: list[_Member] = []
    for proposer in database.list_proposers(enabled_only=True):
        config = provider_by_id.get(str(proposer["provider_id"]))
        members.append(
            _Member(
                agent_id=str(proposer["agent_id"]),
                name=str(proposer["name"]),
                provider_id=str(proposer["provider_id"]),
                model=config.model if config is not None else "unavailable",
                config=config,
            )
        )
    if settings.include_rules:
        members.append(
            _Member(
                agent_id="system:rules-baseline",
                name="Rules baseline",
                provider_id="rules-baseline",
                model="rules-v1",
                config=ProviderConfig(
                    id="rules-baseline",
                    kind="rules",
                    base_url=None,
                    model="rules-v1",
                    api_key_env=None,
                ),
            )
        )
    return members


async def _vote_for_member(
    member: _Member,
    objective: str,
    evidence: EvidenceSummary,
    settings: Any,
    semaphore: asyncio.Semaphore,
) -> CouncilVote:
    if member.config is None:
        return CouncilVote(
            member.agent_id,
            member.name,
            member.provider_id,
            member.model,
            False,
            reason_code="PROVIDER_UNAVAILABLE",
        )
    async with semaphore:
        try:
            provider: ProposalProvider = create_proposer(
                member.config, timeout_seconds=settings.timeout_seconds
            )
            raw = await asyncio.wait_for(
                provider.propose(objective, evidence), timeout=settings.timeout_seconds
            )
            proposal = validate_proposal(raw)
            return CouncilVote(
                member.agent_id,
                member.name,
                member.provider_id,
                member.model,
                True,
                proposal=proposal,
            )
        except ProviderFailure as exc:
            return CouncilVote(
                member.agent_id,
                member.name,
                member.provider_id,
                member.model,
                False,
                reason_code=exc.reason_code,
            )
        except InvalidProposalOutput:
            return CouncilVote(
                member.agent_id,
                member.name,
                member.provider_id,
                member.model,
                False,
                reason_code="INVALID_MODEL_OUTPUT",
            )
        except (asyncio.TimeoutError, TimeoutError):
            return CouncilVote(
                member.agent_id,
                member.name,
                member.provider_id,
                member.model,
                False,
                reason_code="TIMEOUT",
            )
        except Exception:
            # Do not include provider exception text; it can contain URLs or headers.
            return CouncilVote(
                member.agent_id,
                member.name,
                member.provider_id,
                member.model,
                False,
                reason_code="PROVIDER_UNAVAILABLE",
            )


async def collect_votes(
    members: list[_Member],
    objective: str,
    evidence: EvidenceSummary,
    settings: Any,
    *,
    deadline_seconds: float = COUNCIL_DEADLINE_SECONDS,
) -> list[CouncilVote]:
    """Run independent calls with bounded concurrency and a total wall-clock deadline."""
    semaphore = asyncio.Semaphore(COUNCIL_MAX_CONCURRENCY)
    tasks = [
        asyncio.create_task(_vote_for_member(member, objective, evidence, settings, semaphore))
        for member in members
    ]
    if not tasks:
        return []
    done, pending = await asyncio.wait(tasks, timeout=deadline_seconds)
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    votes: list[CouncilVote] = []
    for member, task in zip(members, tasks, strict=True):
        if task not in done:
            votes.append(
                CouncilVote(
                    member.agent_id,
                    member.name,
                    member.provider_id,
                    member.model,
                    False,
                    reason_code="TIMEOUT",
                )
            )
            continue
        try:
            votes.append(task.result())
        except Exception:
            votes.append(
                CouncilVote(
                    member.agent_id,
                    member.name,
                    member.provider_id,
                    member.model,
                    False,
                    reason_code="PROVIDER_UNAVAILABLE",
                )
            )
    return votes


def _proposal_payload(proposal: Any | None) -> dict[str, object] | None:
    return proposal.model_dump(mode="json") if proposal is not None else None


def _audit_proposal(
    database: ContractDatabase,
    user: UserResponse,
    *,
    objective: str,
    status: str,
    reason_code: str | None,
    evidence: EvidenceSummary | None,
    votes: list[CouncilVote],
) -> None:
    members = [
        {
            "agent_id": vote.agent_id,
            "provider_id": vote.provider_id,
            "model": vote.model,
            "valid": vote.valid,
            "proposal": _proposal_payload(vote.proposal) if vote.valid else None,
            "reason_code": vote.reason_code if not vote.valid else None,
        }
        for vote in votes
    ]
    event = AuditService(database).build_event(
        event_type=AuditEventType.AGENT_PROPOSAL,
        agent_id=user.agent_id or user.username,
        requested_by=user.username,
        contract_id=None,
        contract_version=None,
        action_name=None,
        decision=None,
        contract_status=None,
        reason=(
            "Advisory proposal request was rate limited."
            if status == "rate_limited"
            else "Advisory council completed without granting execution authority."
        ),
        metadata={
            "objective": objective,
            "evidence_summary": evidence.model_dump(mode="json") if evidence else None,
            "members": members,
            "status": status,
            "reason_code": reason_code,
        },
    )
    AuditService(database).record_event(event)


def _response_member(vote: CouncilVote) -> CouncilMemberResponse:
    return CouncilMemberResponse(
        agent_id=vote.agent_id,
        name=vote.name,
        provider_id=vote.provider_id,
        model=vote.model,
        valid=vote.valid,
        proposal=(
            ProposalDecision.model_validate(vote.proposal.model_dump(mode="python"))
            if vote.proposal is not None
            else None
        ),
        reason_code=vote.reason_code,
    )


@router.post("/proposals", response_model=ProposalResponse)
async def create_advisory_proposal(
    payload: ProposalRequest,
    request: Request,
    database: ContractDatabase = Depends(get_contract_database),
    user: UserResponse = Depends(require_roles(UserRole.ADMIN, UserRole.AGENT)),
) -> ProposalResponse:
    user_key = str(user.user_id)
    if not database.consume_agent_proposal_rate_limit(
        user_key=user_key, now=_clock(), interval_seconds=RATE_LIMIT_SECONDS
    ):
        _audit_proposal(
            database,
            user,
            objective=payload.objective,
            status="rate_limited",
            reason_code="RATE_LIMITED",
            evidence=None,
            votes=[],
        )
        raise HTTPException(status_code=429, detail={"code": "RATE_LIMITED"})

    try:
        raw_evidence = await read_monitor_status_payload(database, user)
        evidence = build_evidence_summary(raw_evidence)
    except NoEvidenceError as exc:
        code = exc.reason_code
        response = ProposalResponse(
            status="no_evidence",
            reason_code=code,
            members=[],
            consensus_proposal=None,
            review_hint=False,
            evidence_summary=None,
        )
        _audit_proposal(
            database,
            user,
            objective=payload.objective,
            status=response.status,
            reason_code=code,
            evidence=None,
            votes=[],
        )
        return response
    except Exception:
        code = "MONITOR_AUTHORITY_UNAVAILABLE"
        response = ProposalResponse(
            status="no_evidence",
            reason_code=code,
            members=[],
            consensus_proposal=None,
            review_hint=False,
            evidence_summary=None,
        )
        _audit_proposal(
            database,
            user,
            objective=payload.objective,
            status=response.status,
            reason_code=code,
            evidence=None,
            votes=[],
        )
        return response

    settings = getattr(request.app.state, "proposer_settings", None)
    if settings is None:
        from app.services.proposers.config import load_proposer_settings

        settings = load_proposer_settings()
    members = _members(database, settings)
    votes = await collect_votes(members, payload.objective, evidence, settings)
    decision = aggregate_votes(votes)
    reason_code = None
    if decision.status == "no_proposal":
        reason_code = "ALL_VOTES_INVALID" if votes else "NO_ENABLED_PROPOSERS"
    response = ProposalResponse(
        status=decision.status,
        reason_code=reason_code,
        members=[_response_member(vote) for vote in votes],
        consensus_proposal=(
            ProposalDecision.model_validate(decision.consensus_proposal.model_dump(mode="python"))
            if decision.consensus_proposal is not None
            else None
        ),
        review_hint=decision.review_hint,
        evidence_summary=EvidenceSummaryResponse.model_validate(evidence.model_dump(mode="python")),
    )
    _audit_proposal(
        database,
        user,
        objective=payload.objective,
        status=response.status,
        reason_code=reason_code,
        evidence=evidence,
        votes=votes,
    )
    return response
