"""Unit tests for deterministic server-side contract digest generation."""

from __future__ import annotations

import re

import pytest

from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import AgentIdentity
from app.schemas.v1.contracts import ContractConstraints, ContractCreate
from app.utils.digest import canonicalize_contract_payload, compute_contract_digest


def _make_contract(parameters: dict) -> ContractCreate:
    return ContractCreate(
        agent=AgentIdentity(
            agent_id="agent-k8s-remediator-01",
            agent_name="Kubernetes Remediation Agent",
        ),
        requested_by="sre-oncall@agentshield.local",
        action=ActionRequest(
            action="scale_deployment",
            target="deployment/checkout-api",
            namespace="prod-checkout",
            parameters=parameters,
        ),
        constraints=ContractConstraints(
            requires_approval=True,
            max_executions=1,
            expires_in_seconds=900,
        ),
    )


def test_compute_contract_digest_format_and_determinism() -> None:
    contract = _make_contract({"replicas": 3, "reason": "cpu_saturation"})
    digest_a = compute_contract_digest(contract, version=1)
    digest_b = compute_contract_digest(contract, version=1)

    assert re.fullmatch(r"sha256:[0-9a-f]{64}", digest_a)
    assert digest_a == digest_b


def test_compute_contract_digest_is_key_order_independent() -> None:
    contract_first = _make_contract(
        {
            "zeta": 1,
            "alpha": {"b": 2, "a": 1},
            "replicas": 3,
        }
    )
    contract_reordered = _make_contract(
        {
            "replicas": 3,
            "alpha": {"a": 1, "b": 2},
            "zeta": 1,
        }
    )

    assert compute_contract_digest(contract_first, version=1) == compute_contract_digest(
        contract_reordered,
        version=1,
    )


def test_compute_contract_digest_changes_when_security_fields_or_version_change() -> None:
    base = _make_contract({"replicas": 3})
    base_digest = compute_contract_digest(base, version=1)

    # Version change
    assert compute_contract_digest(base, version=2) != base_digest

    # Parameter change
    changed_params = _make_contract({"replicas": 5})
    assert compute_contract_digest(changed_params, version=1) != base_digest

    # Constraint change
    changed_constraints = base.model_copy(
        update={
            "constraints": ContractConstraints(
                requires_approval=False,
                max_executions=1,
                expires_in_seconds=900,
            )
        }
    )
    assert compute_contract_digest(changed_constraints, version=1) != base_digest

    # Requester change
    changed_requester = base.model_copy(update={"requested_by": "other-user@agentshield.local"})
    assert compute_contract_digest(changed_requester, version=1) != base_digest


def test_canonicalize_contract_payload_contains_expected_fields() -> None:
    contract = _make_contract({"replicas": 3})
    canonical = canonicalize_contract_payload(contract, version=1)

    assert set(canonical.keys()) == {
        "contract_version",
        "agent",
        "requested_by",
        "action",
        "constraints",
    }
    assert canonical["contract_version"] == 1


@pytest.mark.parametrize("bad_version", [0, -1, True, "1"])
def test_canonicalize_contract_payload_rejects_invalid_version(bad_version: object) -> None:
    contract = _make_contract({"replicas": 3})
    with pytest.raises(ValueError):
        canonicalize_contract_payload(contract, version=bad_version)  # type: ignore[arg-type]
