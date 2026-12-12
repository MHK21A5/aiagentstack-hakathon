"""Deterministic policy evaluation service for AgentShield contracts.

This module is intentionally decoupled from FastAPI routes and persistence.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import re

from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractStatus

# Initial deterministic allowlist of Kubernetes MCP action identifiers.
# Any action outside this set receives PolicyDecision.BLOCK.
DEFAULT_ALLOWED_ACTIONS: frozenset[str] = frozenset(
    {
        "get_pods",
        "list_pods",
        "get_deployments",
        "describe_pod",
        "get_pod_logs",
        "scale_deployment",
        "restart_deployment",
    }
)

# Mutating or sensitive allowlisted actions that always require human approval
# regardless of client-supplied constraints.requires_approval.
REVIEW_REQUIRED_ACTIONS: frozenset[str] = frozenset(
    {
        "restart_deployment",
    }
)

READ_ONLY_ACTIONS: frozenset[str] = frozenset(
    {
        "get_pods",
        "list_pods",
        "get_deployments",
        "describe_pod",
        "get_pod_logs",
    }
)

_K8S_RESOURCE_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")


def _is_valid_agentshield_target(target: str) -> bool:
    """Validate single-segment collection or <pod|deployment>/<name> without traversal."""
    if target in {"pods", "deployments"}:
        return True
    if "/" not in target:
        return False
    kind, name = target.split("/", 1)
    if kind not in {"pod", "deployment"}:
        return False
    if "/" in name or ".." in name:
        return False
    return _K8S_RESOURCE_NAME_RE.fullmatch(name) is not None


@dataclass(frozen=True)
class PolicyEvaluationResult:
    """Outcome of evaluating an action and its constraints against policy rules."""

    decision: PolicyDecision
    initial_status: ContractStatus
    reason: str


def map_decision_to_contract_status(decision: PolicyDecision) -> ContractStatus:
    """Map a policy decision to the initial ContractStatus.

    Security invariant:
    - BLOCK never produces ACTIVE or PENDING_APPROVAL.
    - REVIEW produces PENDING_APPROVAL.
    - ALLOW produces ACTIVE.
    """
    if decision == PolicyDecision.BLOCK:
        return ContractStatus.REVOKED
    if decision == PolicyDecision.REVIEW:
        return ContractStatus.PENDING_APPROVAL
    return ContractStatus.ACTIVE


class PolicyEvaluator:
    """Deterministic allowlist-based policy evaluator."""

    def __init__(self, allowed_actions: Iterable[str] | None = None) -> None:
        self._allowed_actions: frozenset[str] = (
            frozenset(allowed_actions)
            if allowed_actions is not None
            else DEFAULT_ALLOWED_ACTIONS
        )

    @property
    def allowed_actions(self) -> frozenset[str]:
        """Return the immutable set of currently allowlisted action names."""
        return self._allowed_actions

    def evaluate(
        self,
        action: ActionRequest,
        constraints: ContractConstraints,
    ) -> PolicyEvaluationResult:
        """Evaluate an ActionRequest and ContractConstraints deterministically.

        Rules:
        1. Non-allowlisted action -> BLOCK (status: REVOKED).
        2. Allowlisted action with requires_approval=True -> REVIEW (status: PENDING_APPROVAL).
        3. Allowlisted action with requires_approval=False -> ALLOW (status: ACTIVE).
        """
        is_demo_target = action.namespace == "demo" and action.target == "deployment/demo-app"
        is_agentshield_read = (
            action.namespace == "agentshield"
            and action.action in READ_ONLY_ACTIONS
            and _is_valid_agentshield_target(action.target)
        )
        if not (is_demo_target or is_agentshield_read):
            decision = PolicyDecision.BLOCK
            return PolicyEvaluationResult(
                decision=decision,
                initial_status=map_decision_to_contract_status(decision),
                reason="Target is outside the permitted policy scope.",
            )

        if action.action not in self._allowed_actions:
            decision = PolicyDecision.BLOCK
            return PolicyEvaluationResult(
                decision=decision,
                initial_status=map_decision_to_contract_status(decision),
                reason=f"Action '{action.action}' is not in the policy allowlist.",
            )

        if action.action in REVIEW_REQUIRED_ACTIONS:
            decision = PolicyDecision.REVIEW
            return PolicyEvaluationResult(
                decision=decision,
                initial_status=map_decision_to_contract_status(decision),
                reason=(
                    f"Action '{action.action}' requires mandatory server-enforced human approval."
                ),
            )

        if action.action == "scale_deployment":
            replicas = action.parameters.get("replicas")
            if type(replicas) is not int or not 1 <= replicas <= 3:
                decision = PolicyDecision.BLOCK
                return PolicyEvaluationResult(
                    decision=decision,
                    initial_status=map_decision_to_contract_status(decision),
                    reason="Scale replicas must be an integer from 1 through 3.",
                )
            return PolicyEvaluationResult(
                decision=(
                    PolicyDecision.REVIEW
                    if constraints.requires_approval
                    else PolicyDecision.ALLOW
                ),
                initial_status=(
                    ContractStatus.PENDING_APPROVAL
                    if constraints.requires_approval
                    else ContractStatus.ACTIVE
                ),
                reason=(
                    "Scale is within bounds and requires human approval."
                    if constraints.requires_approval
                    else "Scale target and replica count are within policy bounds."
                ),
            )

        if constraints.requires_approval:
            decision = PolicyDecision.REVIEW
            return PolicyEvaluationResult(
                decision=decision,
                initial_status=map_decision_to_contract_status(decision),
                reason=f"Action '{action.action}' requires human approval.",
            )

        decision = PolicyDecision.ALLOW
        return PolicyEvaluationResult(
            decision=decision,
            initial_status=map_decision_to_contract_status(decision),
            reason=f"Action '{action.action}' is allowlisted and approval is not required.",
        )


def evaluate_policy(
    action: ActionRequest,
    constraints: ContractConstraints,
    allowed_actions: Iterable[str] | None = None,
) -> PolicyEvaluationResult:
    """Evaluate policy rules using the deterministic PolicyEvaluator."""
    return PolicyEvaluator(allowed_actions=allowed_actions).evaluate(
        action=action,
        constraints=constraints,
    )
