"""Pure deterministic aggregation for independent advisory proposer votes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.services.proposers.validation import Proposal


CouncilStatus = Literal["consensus", "split", "no_proposal"]


@dataclass(frozen=True)
class CouncilVote:
    agent_id: str
    name: str
    provider_id: str
    model: str
    valid: bool
    proposal: Proposal | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class CouncilDecision:
    status: CouncilStatus
    consensus_proposal: Proposal | None
    review_hint: bool


def aggregate_votes(votes: list[CouncilVote]) -> CouncilDecision:
    """Aggregate valid votes only; never authorize or mutate a contract."""
    valid_votes = [vote for vote in votes if vote.valid and vote.proposal is not None]
    if not valid_votes:
        return CouncilDecision("no_proposal", None, False)

    keys = {
        (vote.proposal.proposed_action, vote.proposal.replicas)
        for vote in valid_votes
        if vote.proposal is not None
    }
    status: CouncilStatus = "consensus" if len(keys) == 1 else "split"
    representative = None
    if status == "consensus":
        representative_vote = min(valid_votes, key=lambda vote: vote.agent_id)
        representative = representative_vote.proposal
    review_hint = status == "split" or any(
        vote.proposal is not None
        and (
            vote.proposal.proposed_action == "restart_deployment"
            or vote.proposal.confidence == "low"
        )
        for vote in valid_votes
    )
    return CouncilDecision(status, representative, review_hint)
