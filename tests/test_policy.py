"""Unit tests for deterministic policy evaluation service."""

from __future__ import annotations

from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractStatus
from app.services.policy import (
    DEFAULT_ALLOWED_ACTIONS,
    PolicyEvaluator,
    evaluate_policy,
)


def _action(name: str) -> ActionRequest:
    return ActionRequest(
        action=name,
        target="deployment/checkout-api",
        namespace="prod-checkout",
        parameters={"replicas": 3},
    )


def test_allowlisted_action_without_approval_returns_allow_and_active() -> None:
    result = evaluate_policy(
        action=_action("get_pods"),
        constraints=ContractConstraints(
            requires_approval=False,
            max_executions=2,
            expires_in_seconds=300,
        ),
    )
    assert "get_pods" in DEFAULT_ALLOWED_ACTIONS
    assert result.decision == PolicyDecision.ALLOW
    assert result.initial_status == ContractStatus.ACTIVE


def test_allowlisted_action_with_approval_returns_review_and_pending_approval() -> None:
    result = evaluate_policy(
        action=_action("scale_deployment"),
        constraints=ContractConstraints(
            requires_approval=True,
            max_executions=1,
            expires_in_seconds=900,
        ),
    )
    assert "scale_deployment" in DEFAULT_ALLOWED_ACTIONS
    assert result.decision == PolicyDecision.REVIEW
    assert result.initial_status == ContractStatus.PENDING_APPROVAL


def test_non_allowlisted_action_returns_block_and_never_executable() -> None:
    for requires_approval in (False, True):
        result = evaluate_policy(
            action=_action("delete_namespace"),
            constraints=ContractConstraints(
                requires_approval=requires_approval,
                max_executions=1,
                expires_in_seconds=300,
            ),
        )
        assert "delete_namespace" not in DEFAULT_ALLOWED_ACTIONS
        assert result.decision == PolicyDecision.BLOCK
        assert result.initial_status == ContractStatus.REVOKED
        assert result.initial_status not in {
            ContractStatus.ACTIVE,
            ContractStatus.PENDING_APPROVAL,
        }


def test_policy_evaluator_supports_custom_allowlist() -> None:
    evaluator = PolicyEvaluator(allowed_actions={"custom_read"})
    allowed = evaluator.evaluate(
        action=_action("custom_read"),
        constraints=ContractConstraints(
            requires_approval=False,
            max_executions=1,
            expires_in_seconds=60,
        ),
    )
    blocked = evaluator.evaluate(
        action=_action("get_pods"),
        constraints=ContractConstraints(
            requires_approval=False,
            max_executions=1,
            expires_in_seconds=60,
        ),
    )

    assert allowed.decision == PolicyDecision.ALLOW
    assert blocked.decision == PolicyDecision.BLOCK


def test_review_required_actions_enforce_review_even_when_requires_approval_is_false() -> None:
    for action_name in ("scale_deployment", "restart_deployment"):
        result = evaluate_policy(
            action=_action(action_name),
            constraints=ContractConstraints(
                requires_approval=False,
                max_executions=1,
                expires_in_seconds=300,
            ),
        )
        assert result.decision == PolicyDecision.REVIEW
        assert result.initial_status == ContractStatus.PENDING_APPROVAL
