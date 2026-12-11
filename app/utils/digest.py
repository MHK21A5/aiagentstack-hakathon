"""Deterministic SHA-256 contract digest generation."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.schemas.v1.contracts import ContractCreate


def canonicalize_contract_payload(
    contract: ContractCreate,
    version: int,
) -> dict[str, Any]:
    """Build the canonical dictionary hashed into a contract digest.

    Included fields:
    - ``contract_version``: Server-assigned integer contract revision (>= 1).
    - ``agent``: ``agent_id`` and ``agent_name``.
    - ``requested_by``: Submitting principal identifier.
    - ``action``: ``action``, ``target``, ``namespace``, and ``parameters``.
    - ``constraints``: ``requires_approval``, ``max_executions``, ``expires_in_seconds``.

    Excluded fields:
    - Server-assigned instance metadata (``contract_id``, ``created_at``, ``expires_at``,
      ``status``, ``policy_decision``) so the digest uniquely fingerprints the
      security-relevant contract specification and version.
    """
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ValueError("version must be a positive integer (>= 1).")

    return {
        "contract_version": version,
        "agent": contract.agent.model_dump(mode="json"),
        "requested_by": contract.requested_by,
        "action": contract.action.model_dump(mode="json"),
        "constraints": contract.constraints.model_dump(mode="json"),
    }


def compute_contract_digest(contract: ContractCreate, version: int = 1) -> str:
    """Compute a deterministic ``sha256:<hex>`` digest for a contract version."""
    canonical_payload = canonicalize_contract_payload(contract=contract, version=version)
    canonical_json = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    hex_digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    return f"sha256:{hex_digest}"
