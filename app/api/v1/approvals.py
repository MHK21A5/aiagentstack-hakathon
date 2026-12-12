"""Approval management endpoints for AgentShield API v1."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.deps import get_contract_database, require_roles
from app.db.database import ContractDatabase
from app.schemas.v1.approvals import ApprovalRequest, ApprovalResponse
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractStatus
from app.schemas.v1.errors import ErrorResponse
from app.services.approval_service import ApprovalService

router = APIRouter(prefix="/approvals", tags=["Approvals"])


@router.get(
    "",
    response_model=list[dict[str, object]],
    status_code=status.HTTP_200_OK,
    summary="List contracts awaiting human approval",
)
def list_pending_approvals(
    _reviewer: UserResponse = Depends(require_roles(UserRole.APPROVER, UserRole.ADMIN)),
    database: ContractDatabase = Depends(get_contract_database),
) -> list[dict[str, object]]:
    """Return pending REVIEW contracts in the dashboard approval-card shape."""
    items: list[dict[str, object]] = []
    for contract in database.list_contracts():
        if (
            contract.status != ContractStatus.PENDING_APPROVAL
            or contract.policy_decision != PolicyDecision.REVIEW
        ):
            continue
        items.append({
            "id": str(contract.contract_id),
            "tool": contract.action.action,
            "normalizedArgs": {
                "namespace": contract.action.namespace,
                "target": contract.action.target,
                **contract.action.parameters,
            },
            "riskText": "This contract requires human review before execution.",
            "deadline": contract.expires_at.isoformat(),
            "action_digest": contract.digest,
            "version": contract.version,
            "state": "REVIEW",
            "decision": contract.policy_decision.value,
        })
    return items


def get_approval_service(
    database: ContractDatabase = Depends(get_contract_database),
) -> ApprovalService:
    """Build an ApprovalService wired to the configured database."""
    return ApprovalService(database=database)


@router.post(
    "",
    response_model=ApprovalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an approval or rejection decision for a pending contract",
    responses={
        404: {"model": ErrorResponse, "description": "Contract not found"},
        409: {
            "model": ErrorResponse,
            "description": "Approval conflict, expired contract, or version/digest mismatch",
        },
        422: {"model": ErrorResponse, "description": "Schema validation failed"},
    },
)
def submit_approval(
    payload: ApprovalRequest,
    reviewer: UserResponse = Depends(require_roles(UserRole.APPROVER, UserRole.ADMIN)),
    service: ApprovalService = Depends(get_approval_service),
) -> ApprovalResponse:
    """Validate and atomically record an approval decision for a pending contract."""
    return service.submit_approval(payload, reviewer_username=reviewer.username)
