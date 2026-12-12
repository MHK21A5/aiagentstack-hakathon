"""Admin-only user and RBAC role management endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_contract_database, require_roles
from app.db.database import ContractDatabase
from app.schemas.v1.auth import RoleUpdateRequest, UserResponse, UserRole
from app.services.auth_service import AgentIdConflictError, AuthService, UserNotFoundError

router = APIRouter(prefix="/admin", tags=["Admin"])


def get_auth_service(
    database: ContractDatabase = Depends(get_contract_database),
) -> AuthService:
    """Build an AuthService wired to the configured database."""
    return AuthService(database=database)


@router.get(
    "/users",
    response_model=list[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="List all registered users (ADMIN only)",
)
def list_users(
    _admin: UserResponse = Depends(require_roles(UserRole.ADMIN)),
    service: AuthService = Depends(get_auth_service),
) -> list[UserResponse]:
    """List all user accounts without password hashes."""
    return service.list_users()


@router.patch(
    "/users/{user_id}/role",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign an RBAC role to a user (ADMIN only)",
)
def update_user_role(
    user_id: UUID,
    payload: RoleUpdateRequest,
    admin_user: UserResponse = Depends(require_roles(UserRole.ADMIN)),
    service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Update a user's RBAC role and record an audit event."""
    try:
        return service.update_user_role(
            target_user_id=user_id,
            payload=payload,
            admin_user=admin_user,
        )
    except AgentIdConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
