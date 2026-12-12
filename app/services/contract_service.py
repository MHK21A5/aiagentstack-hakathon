"""Contract creation and retrieval orchestration service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.contracts import ContractCreate, ContractResponse
from app.services.audit_service import AuditService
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
        audit_service: AuditService | None = None,
    ) -> None:
        self._database = database
        self._policy_evaluator = policy_evaluator or PolicyEvaluator()
        self._audit_service = audit_service or AuditService(database=database)

    def create_contract(
        self,
        payload: ContractCreate,
        *,
        audit_event_type: AuditEventType = AuditEventType.CONTRACT_CREATED,
        audit_metadata: dict[str, Any] | None = None,
    ) -> ContractResponse:
        """Create, evaluate, digest, validate, audit, and persist a new v1 contract."""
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

        metadata = {"source": "rest_api", "target": payload.action.target, "namespace": payload.action.namespace}
        if audit_metadata:
            metadata.update(audit_metadata)

        audit_entry = self._audit_service.build_event(
            event_type=audit_event_type,
            agent_id=payload.agent.agent_id,
            requested_by=payload.requested_by,
            contract_id=contract.contract_id,
            contract_version=contract.version,
            action_name=payload.action.action,
            decision=contract.policy_decision,
            contract_status=contract.status,
            reason=policy_result.reason,
            metadata=metadata,
            timestamp=created_at,
        )

        with self._database.atomic_transaction() as conn:
            self._database.save_contract_in_tx(
                conn,
                contract,
                requested_by=payload.requested_by,
            )
            self._audit_service.record_event(audit_entry, conn=conn)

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
