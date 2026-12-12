"""Read-only audit log endpoints for AgentShield API v1."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime

from app.api.deps import get_contract_database, require_roles
from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditLogEntry, AuditLogListResponse
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.errors import ErrorResponse
from app.services.audit_service import AuditService

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


def get_audit_service(
    database: ContractDatabase = Depends(get_contract_database),
) -> AuditService:
    """Build an AuditService wired to the configured database."""
    return AuditService(database=database)


@router.get(
    "",
    response_model=AuditLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="List immutable audit log events",
)
def list_audit_logs(
    agent_id: str | None = Query(default=None, description="Filter by agent_id."),
    contract_id: UUID | None = Query(default=None, description="Filter by contract_id."),
    action_name: str | None = Query(default=None, description="Filter by action_name."),
    decision: PolicyDecision | None = Query(default=None, description="Filter by policy decision."),
    start_time: AwareDatetime | None = Query(default=None, description="Filter events at or after UTC timestamp."),
    end_time: AwareDatetime | None = Query(default=None, description="Filter events at or before UTC timestamp."),
    limit: int = Query(default=50, ge=1, le=200, description="Page size (1..200)."),
    offset: int = Query(default=0, ge=0, description="Pagination offset."),
    _auditor: UserResponse = Depends(require_roles(UserRole.AUDITOR, UserRole.ADMIN)),
    service: AuditService = Depends(get_audit_service),
) -> AuditLogListResponse:
    """Query immutable audit log entries with optional filters and pagination."""
    return service.list_events(
        agent_id=agent_id,
        contract_id=contract_id,
        action_name=action_name,
        decision=decision,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{event_id}",
    response_model=AuditLogEntry,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single audit log event by UUID",
    responses={
        404: {"model": ErrorResponse, "description": "Audit event not found"},
    },
)
def get_audit_log(
    event_id: UUID,
    _auditor: UserResponse = Depends(require_roles(UserRole.AUDITOR, UserRole.ADMIN)),
    service: AuditService = Depends(get_audit_service),
) -> AuditLogEntry:
    """Retrieve a single immutable audit log entry by its UUID."""
    return service.get_event(event_id)
