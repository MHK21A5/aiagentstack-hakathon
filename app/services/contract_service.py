"""Contract creation and retrieval orchestration service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from app.db.database import ContractDatabase
from app.schemas.v1.contracts import ContractCreate, ContractResponse
from app.services.policy import PolicyEvaluator
from app.utils.digest import compute_contract_digest


class ContractNotFoundError(Exception):
    """Raised when a requested contract UUID does not exist in storage."""

    def __init__(self, contract_id: UUID) -> None:
        self.contract_id = contract_id
        super().__init__(f"Contract '{contract_id}' was not found.")


class ContractService:
    """Coordinates policy evaluation, digest computation, and persistence."""

    def __init__(
        self,
        database: ContractDatabase,
        policy_evaluator: PolicyEvaluator | None = None,
    ) -> None:
        self._database = database
        self._policy_evaluator = policy_evaluator or PolicyEvaluator()

    def create_contract(self, payload: ContractCreate) -> ContractResponse:
        """Create, evaluate, digest, validate, and persist a new v1 contract."""
        contract_id = uuid4()
        version = 1
        created_at = datetime.now(timezone.utc)
        expires_at = created_at + timedelta(seconds=payload.constraints.expires_in_seconds)

        policy_result = self._policy_evaluator.evaluate(
            action=payload.action,
            constraints=payload.constraints,
        )
        digest = compute_contract_digest(payload, version=version)

        contract = ContractResponse(
            contract_id=contract_id,
            version=version,
            status=policy_result.initial_status,
            agent=payload.agent,
            action=payload.action,
            constraints=payload.constraints,
            policy_decision=policy_result.decision,
            digest=digest,
            created_at=created_at,
            expires_at=expires_at,
        )
        self._database.save_contract(contract, requested_by=payload.requested_by)
        return contract

    def list_contracts(self) -> list[ContractResponse]:
        """Return all persisted contracts without exposing internal DB columns."""
        return self._database.list_contracts()

    def get_contract(self, contract_id: UUID) -> ContractResponse:
        """Return a single contract by UUID or raise ContractNotFoundError."""
        contract = self._database.get_contract(contract_id)
        if contract is None:
            raise ContractNotFoundError(contract_id)
        return contract
