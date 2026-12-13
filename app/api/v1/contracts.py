"""Contract management endpoints for AgentShield API v1."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import (
    AuthorizationDeniedError,
    get_contract_database,
    record_authorization_denied,
    require_roles,
)
from app.db.database import ContractDatabase
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.contracts import ContractCreate, ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorResponse
from app.services.audit_service import AuditService
from app.services.contract_service import ContractService
from app.services.monitor_authority import MONITOR_PRINCIPAL

router = APIRouter(prefix="/contracts", tags=["Contracts"])


def get_contract_service(
    database: ContractDatabase = Depends(get_contract_database),
) -> ContractService:
    """Build a ContractService wired to the configured database."""
    return ContractService(database=database)


@router.post(
    "",
    response_model=ContractResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new action contract",
    responses={
        401: {"model": ErrorResponse, "description": "Authentication required"},
        403: {"model": ErrorResponse, "description": "Insufficient permissions"},
        422: {"model": ErrorResponse, "description": "Schema validation failed"},
    },
)
def create_contract(
    payload: ContractCreate,
    current_user: UserResponse = Depends(require_roles(UserRole.AGENT, UserRole.ADMIN)),
    service: ContractService = Depends(get_contract_service),
) -> ContractResponse:
    """Validate, bind identity, policy-evaluate, digest, and persist a new contract."""
    if payload.agent.agent_id == MONITOR_PRINCIPAL:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reserved system principal cannot be used through the public API.",
        )
    bound_agent = payload.agent
    if current_user.role == UserRole.AGENT:
        bound_agent = payload.agent.model_copy(
            update={"agent_id": current_user.agent_id or f"agent-{current_user.username}"}
        )
    bound_payload = payload.model_copy(
        update={
            "agent": bound_agent,
            "requested_by": current_user.username,
        }
    )
    return service.create_contract(bound_payload)


@router.get(
    "",
    response_model=list[ContractResponse],
    status_code=status.HTTP_200_OK,
    summary="List contracts visible to the authenticated role",
)
def list_contracts(
    current_user: UserResponse = Depends(
        require_roles(
            UserRole.AGENT,
            UserRole.APPROVER,
            UserRole.ADMIN,
            UserRole.AUDITOR,
        )
    ),
    database: ContractDatabase = Depends(get_contract_database),
) -> list[ContractResponse]:
    """Return all contracts for privileged roles, or only owned contracts for AGENT."""
    if current_user.role == UserRole.AGENT:
        owner_agent_id = current_user.agent_id or f"agent-{current_user.username}"
        return database.list_contracts(agent_id=owner_agent_id)
    return database.list_contracts()


@router.get(
    "/{contract_id}",
    response_model=ContractResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a contract by UUID",
    responses={
        403: {"model": ErrorResponse, "description": "Ownership or role check failed"},
        404: {"model": ErrorResponse, "description": "Contract not found"},
    },
)
def get_contract(
    contract_id: UUID,
    current_user: UserResponse = Depends(
        require_roles(
            UserRole.AGENT,
            UserRole.APPROVER,
            UserRole.ADMIN,
            UserRole.AUDITOR,
        )
    ),
    database: ContractDatabase = Depends(get_contract_database),
    service: ContractService = Depends(get_contract_service),
) -> ContractResponse:
    """Retrieve a single persisted contract by its UUID, enforcing AGENT ownership."""
    contract = service.get_contract(contract_id)
    if current_user.role == UserRole.AGENT:
        owner_agent_id = current_user.agent_id or f"agent-{current_user.username}"
        if contract.agent.agent_id != owner_agent_id:
            reason = (
                f"Agent '{current_user.username}' attempted to access contract "
                f"'{contract_id}' owned by '{contract.agent.agent_id}'."
            )
            record_authorization_denied(
                database=database,
                user=current_user,
                reason=reason,
                resource=f"GET /api/v1/contracts/{contract_id}",
            )
            raise AuthorizationDeniedError("Agents can only view their own contracts.")
    return contract


@router.post(
    "/{contract_id}/revoke",
    response_model=ContractResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke an active contract",
)
def revoke_contract(
    contract_id: UUID,
    current_user: UserResponse = Depends(require_roles(UserRole.AGENT, UserRole.ADMIN)),
    database: ContractDatabase = Depends(get_contract_database),
    service: ContractService = Depends(get_contract_service),
) -> ContractResponse:
    contract = service.get_contract(contract_id)
    if current_user.role == UserRole.AGENT:
        owner = current_user.agent_id or f"agent-{current_user.username}"
        if contract.agent.agent_id != owner:
            record_authorization_denied(
                database=database,
                user=current_user,
                reason=(
                    f"Agent '{current_user.username}' attempted to revoke contract "
                    f"'{contract_id}' owned by '{contract.agent.agent_id}'."
                ),
                resource=f"POST /api/v1/contracts/{contract_id}/revoke",
            )
            raise AuthorizationDeniedError("Agents can only revoke their own contracts.")

    now = datetime.now(timezone.utc)
    if contract.status not in {ContractStatus.ACTIVE, ContractStatus.PENDING_APPROVAL}:
        raise HTTPException(status_code=409, detail="Contract is not revocable.")
    if now >= contract.expires_at:
        with database.atomic_transaction() as conn:
            database.update_contract_status_in_tx(
                conn,
                contract_id=contract.contract_id,
                expected_version=contract.version,
                expected_status=contract.status,
                new_status=ContractStatus.EXPIRED,
            )
        raise HTTPException(status_code=409, detail="Expired contracts cannot be revoked.")

    with database.atomic_transaction() as conn:
        updated = database.update_contract_status_in_tx(
            conn,
            contract_id=contract.contract_id,
            expected_version=contract.version,
            expected_status=contract.status,
            new_status=ContractStatus.REVOKED,
        )
        if updated != 1:
            raise HTTPException(status_code=409, detail="Contract state changed; refresh and retry.")
        audit = AuditService(database)
        audit.record_event(audit.build_event(
            event_type=AuditEventType.CONTRACT_REVOKED,
            agent_id=contract.agent.agent_id,
            requested_by=current_user.username,
            contract_id=contract.contract_id,
            contract_version=contract.version,
            action_name=contract.action.action,
            decision=contract.policy_decision,
            contract_status=ContractStatus.REVOKED,
            reason="Contract revoked by an authorized user.",
            metadata={"actor_role": current_user.role.value},
            timestamp=now,
        ), conn=conn)
    return service.get_contract(contract_id)
