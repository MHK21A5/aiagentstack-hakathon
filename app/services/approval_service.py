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
from app.schemas.v1.contracts import ContractStatus
from app.schemas.v1.errors import ErrorCode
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

    def __init__(self, database: ContractDatabase) -> None:
        self._database = database

    def submit_approval(self, payload: ApprovalRequest) -> ApprovalResponse:
        """Validate and atomically record an APPROVE or REJECT decision."""
        now = datetime.now(timezone.utc)
        expired_error: ApprovalConflictError | None = None

        with self._database.atomic_transaction() as conn:
            contract = self._database.get_contract_in_tx(conn, payload.contract_id)
            if contract is None:
                raise ContractNotFoundError(payload.contract_id)

            existing = self._database.get_approval_for_contract_in_tx(
                conn,
                contract.contract_id,
                contract.version,
            )
            if existing is not None:
                raise ApprovalConflictError(
                    code=ErrorCode.APPROVAL_CONFLICT,
                    message="Contract already has a recorded approval decision.",
                    details={
                        "contract_id": str(contract.contract_id),
                        "contract_version": contract.version,
                        "existing_approval_id": str(existing.approval_id),
                    },
                )

            if contract.status == ContractStatus.EXPIRED:
                raise ApprovalConflictError(
                    code=ErrorCode.CONTRACT_EXPIRED,
                    message="Expired contracts cannot be approved or rejected.",
                    details={"contract_id": str(contract.contract_id)},
                )

            if contract.status == ContractStatus.REVOKED:
                raise ApprovalConflictError(
                    code=ErrorCode.CONTRACT_REVOKED,
                    message="Revoked or policy-blocked contracts cannot be approved or rejected.",
                    details={"contract_id": str(contract.contract_id)},
                )

            if contract.status != ContractStatus.PENDING_APPROVAL:
                raise ApprovalConflictError(
                    code=ErrorCode.APPROVAL_CONFLICT,
                    message=(
                        f"Contract is in '{contract.status.value}' status and is not awaiting approval."
                    ),
                    details={
                        "contract_id": str(contract.contract_id),
                        "status": contract.status.value,
                    },
                )

            if now >= contract.expires_at:
                self._database.update_contract_status_in_tx(
                    conn,
                    contract_id=contract.contract_id,
                    expected_version=contract.version,
                    expected_status=ContractStatus.PENDING_APPROVAL,
                    new_status=ContractStatus.EXPIRED,
                )
                expired_error = ApprovalConflictError(
                    code=ErrorCode.CONTRACT_EXPIRED,
                    message="Contract has expired and can no longer be approved or rejected.",
                    details={
                        "contract_id": str(contract.contract_id),
                        "expires_at": contract.expires_at.isoformat(),
                    },
                )
            else:
                if payload.contract_version != contract.version:
                    raise ApprovalConflictError(
                        code=ErrorCode.VERSION_MISMATCH,
                        message="Submitted contract_version does not match the current contract version.",
                        field="contract_version",
                        details={
                            "contract_id": str(contract.contract_id),
                            "expected_version": contract.version,
                            "submitted_version": payload.contract_version,
                        },
                    )

                if not hmac.compare_digest(payload.digest, contract.digest):
                    raise ApprovalConflictError(
                        code=ErrorCode.DIGEST_MISMATCH,
                        message="Submitted digest does not match the stored contract digest.",
                        field="digest",
                        details={
                            "contract_id": str(contract.contract_id),
                            "contract_version": contract.version,
                        },
                    )

                if payload.decision == ApprovalDecision.APPROVE:
                    approval_status = ApprovalStatus.APPROVED
                    next_contract_status = ContractStatus.ACTIVE
                else:
                    approval_status = ApprovalStatus.REJECTED
                    next_contract_status = ContractStatus.REVOKED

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

                return approval

        if expired_error is not None:
            raise expired_error

        raise RuntimeError("Unexpected approval transaction state.")
