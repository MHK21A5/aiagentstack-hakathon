from __future__ import annotations

import pytest

from app.services.proposers.council import CouncilVote, aggregate_votes
from app.services.proposers.validation import Proposal


def _proposal(action: str = "none", replicas: int | None = None, confidence: str = "medium") -> Proposal:
    return Proposal(
        observation="bounded evidence",
        proposed_action=action,
        replicas=replicas,
        explanation="advisory only",
        confidence=confidence,
    )


def _vote(
    agent_id: str,
    proposal: Proposal | None,
    *,
    valid: bool = True,
    reason_code: str | None = None,
) -> CouncilVote:
    return CouncilVote(
        agent_id=agent_id,
        name=agent_id,
        provider_id="provider",
        model="model",
        valid=valid,
        proposal=proposal,
        reason_code=reason_code,
    )


def test_all_equal_votes_produce_deterministic_consensus() -> None:
    decision = aggregate_votes(
        [
            _vote("member-b", _proposal("scale_deployment", 2)),
            _vote("member-a", _proposal("scale_deployment", 2)),
        ]
    )
    assert decision.status == "consensus"
    assert decision.consensus_proposal is not None
    assert decision.consensus_proposal.proposed_action == "scale_deployment"
    assert decision.consensus_proposal.replicas == 2
    assert decision.review_hint is False


def test_disagreement_produces_split_and_no_merged_proposal() -> None:
    decision = aggregate_votes(
        [_vote("a", _proposal("scale_deployment", 2)), _vote("b", _proposal("none"))]
    )
    assert decision.status == "split"
    assert decision.consensus_proposal is None
    assert decision.review_hint is True


def test_invalid_vote_is_excluded_from_consensus() -> None:
    decision = aggregate_votes(
        [
            _vote("a", _proposal("scale_deployment", 2)),
            _vote("b", _proposal("none"), valid=False, reason_code="INVALID_MODEL_OUTPUT"),
            _vote("c", _proposal("scale_deployment", 2)),
        ]
    )
    assert decision.status == "consensus"
    assert decision.consensus_proposal is not None
    assert decision.consensus_proposal.replicas == 2


def test_all_invalid_votes_produce_no_proposal() -> None:
    decision = aggregate_votes(
        [_vote("a", None, valid=False, reason_code="TIMEOUT"), _vote("b", None, valid=False)]
    )
    assert decision.status == "no_proposal"
    assert decision.consensus_proposal is None
    assert decision.review_hint is False


def test_rules_baseline_conflict_with_model_is_split() -> None:
    decision = aggregate_votes(
        [_vote("rules-baseline", _proposal("restart_deployment")), _vote("model-a", _proposal("none"))]
    )
    assert decision.status == "split"
    assert decision.review_hint is True


@pytest.mark.parametrize(
    "proposal",
    [_proposal("restart_deployment"), _proposal("none", confidence="low")],
)
def test_restart_or_low_confidence_always_sets_review_hint(proposal: Proposal) -> None:
    decision = aggregate_votes([_vote("member", proposal)])
    assert decision.status == "consensus"
    assert decision.review_hint is True
