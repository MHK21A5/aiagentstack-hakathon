"""Shared FastAPI authentication and RBAC dependencies."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse, UserRole
from app.services.audit_service import AuditService
from app.utils.security import TokenError, decode_access_token

_BEARER_SCHEME = HTTPBearer(auto_error=False)


class AuthorizationDeniedError(Exception):
    """Raised when an authenticated user lacks required RBAC role or ownership."""

    def __init__(self, message: str = "Insufficient permissions.") -> None:
        self.message = message
        super().__init__(message)


def get_contract_database(request: Request) -> ContractDatabase:
    """Resolve the initialized ContractDatabase from application state."""
    database = getattr(request.app.state, "database", None)
    if database is None:
        database = ContractDatabase()
        database.init_db()
        request.app.state.database = database
    return database


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
    database: ContractDatabase = Depends(get_contract_database),
) -> UserResponse:
    """Validate Bearer JWT and return the active authenticated UserResponse."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        token_payload = decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = database.get_user_by_id(token_payload.sub)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account is missing or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if token_payload.role != user.role or token_payload.agent_id != user.agent_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is stale for current account privileges.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def record_authorization_denied(
    *,
    database: ContractDatabase,
    user: UserResponse,
    reason: str,
    resource: str,
) -> None:
    """Persist an AUTHORIZATION_DENIED audit event."""
    audit_service = AuditService(database=database)
    entry = audit_service.build_event(
        event_type=AuditEventType.AUTHORIZATION_DENIED,
        agent_id=user.agent_id or user.username,
        requested_by=user.username,
        contract_id=None,
        contract_version=None,
        action_name=None,
        decision=None,
        contract_status=None,
        reason=reason,
        metadata={"role": user.role.value, "resource": resource},
    )
    audit_service.record_event(entry)


def require_roles(*allowed_roles: UserRole) -> Callable[..., UserResponse]:
    """Deny-by-default dependency enforcing that current_user holds an allowed role."""

    def _role_guard(
        request: Request,
        current_user: UserResponse = Depends(get_current_user),
        database: ContractDatabase = Depends(get_contract_database),
    ) -> UserResponse:
        if current_user.role not in allowed_roles:
            reason = (
                f"Role '{current_user.role.value}' is not authorized to access "
                f"{request.method} {request.url.path}."
            )
            record_authorization_denied(
                database=database,
                user=current_user,
                reason=reason,
                resource=f"{request.method} {request.url.path}",
            )
            raise AuthorizationDeniedError(reason)
        return current_user

    return _role_guard
