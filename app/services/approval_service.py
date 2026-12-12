"""Approval decision verification and atomic persistence service."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.db.database import ContractDatabase
from app.schemas.v1.approvals import (
    ApprovalDecision,
    ApprovalRequest,
    ApprovalResponse,
    ApprovalStatus,
)
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.contracts import ContractStatus
from app.schemas.v1.errors import ErrorCode
from app.services.audit_service import AuditService
from app.services.contract_service import ContractNotFoundError


class ApprovalConflictError(Exception):
    """Raised when an approval request violates contract state or binding checks."""

    def __init__(
        self,
        *,
        code: ErrorCode,
        message: str,
        field: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.field = field
        self.details = details
        super().__init__(message)


class ApprovalService:
    """Enforces approval binding, expiration, and atomic state transitions."""

    def __init__(
        self,
        database: ContractDatabase,
        audit_service: AuditService | None = None,
    ) -> None:
        self._database = database
        self._audit_service = audit_service or AuditService(database=database)

    def submit_approval(
        self,
        payload: ApprovalRequest,
        *,
        reviewer_username: str | None = None,
    ) -> ApprovalResponse:
        """Validate and atomically record an APPROVE or REJECT decision."""
        now = datetime.now(timezone.utc)
        conflict_error: ApprovalConflictError | None = None

        with self._database.atomic_transaction() as conn:
            contract = self._database.get_contract_in_tx(conn, payload.contract_id)
            if contract is None:
                raise ContractNotFoundError(payload.contract_id)

            requested_by = (
                self._database.get_contract_requested_by_in_tx(conn, contract.contract_id)
                or "unknown"
            )

            existing = self._database.get_approval_for_contract_in_tx(
                conn,
                contract.contract_id,
                contract.version,
            )
            if existing is not None:
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.APPROVAL_CONFLICT,
                    message="Contract already has a recorded approval decision.",
                    details={
                        "contract_id": str(contract.contract_id),
                        "contract_version": contract.version,
                        "existing_approval_id": str(existing.approval_id),
                    },
                )
            elif contract.status == ContractStatus.EXPIRED:
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.CONTRACT_EXPIRED,
                    message="Expired contracts cannot be approved or rejected.",
                    details={"contract_id": str(contract.contract_id)},
                )
            elif contract.status == ContractStatus.REVOKED:
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.CONTRACT_REVOKED,
                    message="Revoked or policy-blocked contracts cannot be approved or rejected.",
                    details={"contract_id": str(contract.contract_id)},
                )
            elif contract.status != ContractStatus.PENDING_APPROVAL:
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.APPROVAL_CONFLICT,
                    message=(
                        f"Contract is in '{contract.status.value}' status and is not awaiting approval."
                    ),
                    details={
                        "contract_id": str(contract.contract_id),
                        "status": contract.status.value,
                    },
                )
            elif now >= contract.expires_at:
                self._database.update_contract_status_in_tx(
                    conn,
                    contract_id=contract.contract_id,
                    expected_version=contract.version,
                    expected_status=ContractStatus.PENDING_APPROVAL,
                    new_status=ContractStatus.EXPIRED,
                )
                contract = contract.model_copy(update={"status": ContractStatus.EXPIRED})
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.CONTRACT_EXPIRED,
                    message="Contract has expired and can no longer be approved or rejected.",
                    details={
                        "contract_id": str(contract.contract_id),
                        "expires_at": contract.expires_at.isoformat(),
                    },
                )
            elif payload.contract_version != contract.version:
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.VERSION_MISMATCH,
                    message="Submitted contract_version does not match the current contract version.",
                    field="contract_version",
                    details={
                        "contract_id": str(contract.contract_id),
                        "expected_version": contract.version,
                        "submitted_version": payload.contract_version,
                    },
                )
            elif not hmac.compare_digest(payload.digest, contract.digest):
                conflict_error = ApprovalConflictError(
                    code=ErrorCode.DIGEST_MISMATCH,
                    message="Submitted digest does not match the stored contract digest.",
                    field="digest",
                    details={
                        "contract_id": str(contract.contract_id),
                        "contract_version": contract.version,
                    },
                )

            if conflict_error is not None:
                failed_audit = self._audit_service.build_event(
                    event_type=AuditEventType.APPROVAL_FAILED,
                    agent_id=contract.agent.agent_id,
                    requested_by=requested_by,
                    contract_id=contract.contract_id,
                    contract_version=contract.version,
                    action_name=contract.action.action,
                    decision=contract.policy_decision,
                    contract_status=contract.status,
                    approval_status=existing.approval_status if existing is not None else None,
                    reason=conflict_error.message,
                    metadata={
                        "error_code": conflict_error.code.value,
                        "submitted_decision": payload.decision.value,
                        **({"approved_by": reviewer_username} if reviewer_username else {}),
                    },
                    timestamp=now,
                )
                self._audit_service.record_event(failed_audit, conn=conn)
            else:
                if payload.decision == ApprovalDecision.APPROVE:
                    approval_status = ApprovalStatus.APPROVED
                    next_contract_status = ContractStatus.ACTIVE
                    audit_type = AuditEventType.APPROVAL_GRANTED
                    audit_reason = "Contract approved by reviewer and transitioned to ACTIVE."
                else:
                    approval_status = ApprovalStatus.REJECTED
                    next_contract_status = ContractStatus.REVOKED
                    audit_type = AuditEventType.APPROVAL_REJECTED
                    audit_reason = "Contract rejected by reviewer and transitioned to REVOKED."

                approval = ApprovalResponse(
                    approval_id=uuid4(),
                    contract_id=contract.contract_id,
                    contract_version=contract.version,
                    digest=contract.digest,
                    decision=payload.decision,
                    approval_status=approval_status,
                    contract_status=next_contract_status,
                    created_at=now,
                    decided_at=now,
                )

                self._database.insert_approval_in_tx(conn, approval)
                updated_rows = self._database.update_contract_status_in_tx(
                    conn,
                    contract_id=contract.contract_id,
                    expected_version=contract.version,
                    expected_status=ContractStatus.PENDING_APPROVAL,
                    new_status=next_contract_status,
                )
                if updated_rows != 1:
                    raise ApprovalConflictError(
                        code=ErrorCode.APPROVAL_CONFLICT,
                        message="Contract state changed concurrently during approval.",
                        details={"contract_id": str(contract.contract_id)},
                    )

                audit_metadata: dict[str, Any] = {"approval_id": str(approval.approval_id)}
                if reviewer_username is not None:
                    audit_metadata["approved_by"] = reviewer_username

                audit_entry = self._audit_service.build_event(
                    event_type=audit_type,
                    agent_id=contract.agent.agent_id,
                    requested_by=requested_by,
                    contract_id=contract.contract_id,
                    contract_version=contract.version,
                    action_name=contract.action.action,
                    decision=contract.policy_decision,
                    contract_status=next_contract_status,
                    approval_status=approval_status,
                    reason=audit_reason,
                    metadata=audit_metadata,
                    timestamp=now,
                )
                self._audit_service.record_event(audit_entry, conn=conn)

                return approval

        raise conflict_error
