"""Authentication, registration, and admin role management service."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import (
    RoleUpdateRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserRole,
)
from app.services.audit_service import AuditService
from app.utils.security import create_access_token, hash_password, verify_password


_DUMMY_PASSWORD_HASH = hash_password("AgentShieldTimingNormalization!2026")


class AuthenticationError(Exception):
    """Raised when login credentials are invalid or an account is inactive."""


class AgentIdClaimDeniedError(Exception):
    """Raised when self-registration attempts to claim a foreign or custom agent_id."""


class AgentIdConflictError(Exception):
    """Raised when an agent_id is already assigned to another user."""

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id
        super().__init__(f"Agent identity '{agent_id}' is already assigned to another user.")


class UserAlreadyExistsError(Exception):
    """Raised when registering a username that already exists."""

    def __init__(self, username: str) -> None:
        self.username = username
        super().__init__(f"Username '{username}' is already registered.")


class UserNotFoundError(Exception):
    """Raised when a target user UUID does not exist."""

    def __init__(self, user_id: UUID) -> None:
        self.user_id = user_id
        super().__init__(f"User '{user_id}' was not found.")


class AuthService:
    """Handles user registration, Argon2 login, JWT issuance, and admin role updates."""

    def __init__(
        self,
        database: ContractDatabase,
        audit_service: AuditService | None = None,
    ) -> None:
        self._database = database
        self._audit_service = audit_service or AuditService(database=database)

    def register_user(self, payload: UserRegisterRequest) -> UserResponse:
        """Register a new user with the least-privileged AGENT role."""
        expected_agent_id = f"agent-{payload.username}"
        if payload.agent_id is not None and payload.agent_id != expected_agent_id:
            now = datetime.now(timezone.utc)
            audit_entry = self._audit_service.build_event(
                event_type=AuditEventType.AUTHORIZATION_DENIED,
                agent_id=expected_agent_id,
                requested_by=payload.username,
                contract_id=None,
                contract_version=None,
                action_name=None,
                decision=None,
                contract_status=None,
                reason="Self-registration attempted to claim a custom or foreign agent_id.",
                metadata={"claimed_agent_id": payload.agent_id},
                timestamp=now,
            )
            self._audit_service.record_event(audit_entry)
            raise AgentIdClaimDeniedError(
                "Self-registration cannot assign an arbitrary agent_id."
            )

        if self._database.get_user_by_username(payload.username) is not None:
            raise UserAlreadyExistsError(payload.username)
        if self._database.get_user_by_agent_id(expected_agent_id) is not None:
            raise UserAlreadyExistsError(payload.username)

        user_id = uuid4()
        now = datetime.now(timezone.utc)
        bound_agent_id = expected_agent_id
        password_hash = hash_password(payload.password)

        with self._database.atomic_transaction() as conn:
            user = self._database.create_user_in_tx(
                conn,
                user_id=user_id,
                username=payload.username,
                password_hash=password_hash,
                role=UserRole.AGENT,
                agent_id=bound_agent_id,
                is_active=True,
                created_at=now,
            )
            audit_entry = self._audit_service.build_event(
                event_type=AuditEventType.AUTH_REGISTERED,
                agent_id=bound_agent_id,
                requested_by=payload.username,
                contract_id=None,
                contract_version=None,
                action_name=None,
                decision=None,
                contract_status=None,
                reason="User registered with AGENT role.",
                metadata={"user_id": str(user_id), "role": UserRole.AGENT.value},
                timestamp=now,
            )
            self._audit_service.record_event(audit_entry, conn=conn)

        return user

    def login(self, payload: UserLoginRequest) -> TokenResponse:
        """Verify credentials and issue a signed JWT access token."""
        now = datetime.now(timezone.utc)
        found = self._database.get_user_by_username(payload.username)

        if found is None:
            # Run Argon2id verification against a dummy hash to normalize response timing.
            verify_password(payload.password, _DUMMY_PASSWORD_HASH)
            self._record_failed_login(payload.username, "Unknown username.", now)
            raise AuthenticationError("Invalid username or password.")

        user, password_hash = found
        if not verify_password(payload.password, password_hash):
            self._record_failed_login(payload.username, "Invalid password.", now)
            raise AuthenticationError("Invalid username or password.")

        if not user.is_active:
            self._record_failed_login(payload.username, "Account is inactive.", now)
            raise AuthenticationError("Invalid username or password.")

        token, expires_in = create_access_token(
            user_id=user.user_id,
            username=user.username,
            role=user.role,
            agent_id=user.agent_id,
        )

        audit_entry = self._audit_service.build_event(
            event_type=AuditEventType.AUTH_LOGIN_SUCCEEDED,
            agent_id=user.agent_id or user.username,
            requested_by=user.username,
            contract_id=None,
            contract_version=None,
            action_name=None,
            decision=None,
            contract_status=None,
            reason="User authenticated successfully.",
            metadata={"user_id": str(user.user_id), "role": user.role.value},
            timestamp=now,
        )
        self._audit_service.record_event(audit_entry)

        return TokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in_seconds=expires_in,
            user=user,
        )

    def _record_failed_login(
        self,
        username: str,
        reason: str,
        timestamp: datetime,
    ) -> None:
        audit_entry = self._audit_service.build_event(
            event_type=AuditEventType.AUTH_LOGIN_FAILED,
            agent_id=username,
            requested_by=username,
            contract_id=None,
            contract_version=None,
            action_name=None,
            decision=None,
            contract_status=None,
            reason=reason,
            metadata={"username": username},
            timestamp=timestamp,
        )
        self._audit_service.record_event(audit_entry)

    def list_users(self) -> list[UserResponse]:
        """Return all registered users (admin-only)."""
        return self._database.list_users()

    def update_user_role(
        self,
        *,
        target_user_id: UUID,
        payload: RoleUpdateRequest,
        admin_user: UserResponse,
    ) -> UserResponse:
        """Update a user's RBAC role and record an ADMIN_ROLE_CHANGED audit event."""
        now = datetime.now(timezone.utc)
        with self._database.atomic_transaction() as conn:
            existing = self._database.get_user_by_id(target_user_id)
            if existing is None:
                raise UserNotFoundError(target_user_id)

            new_agent_id = (
                payload.agent_id
                if payload.agent_id is not None
                else existing.agent_id
            )
            if new_agent_id is not None:
                existing_owner = self._database.get_user_by_agent_id(new_agent_id)
                if existing_owner is not None and existing_owner.user_id != target_user_id:
                    raise AgentIdConflictError(new_agent_id)
            updated = self._database.update_user_role_in_tx(
                conn,
                user_id=target_user_id,
                role=payload.role,
                agent_id=new_agent_id,
            )
            if updated is None:
                raise UserNotFoundError(target_user_id)

            audit_entry = self._audit_service.build_event(
                event_type=AuditEventType.ADMIN_ROLE_CHANGED,
                agent_id=updated.agent_id or updated.username,
                requested_by=admin_user.username,
                contract_id=None,
                contract_version=None,
                action_name=None,
                decision=None,
                contract_status=None,
                reason=(
                    f"Admin '{admin_user.username}' changed role of '{updated.username}' "
                    f"from {existing.role.value} to {updated.role.value}."
                ),
                metadata={
                    "target_user_id": str(updated.user_id),
                    "previous_role": existing.role.value,
                    "new_role": updated.role.value,
                },
                timestamp=now,
            )
            self._audit_service.record_event(audit_entry, conn=conn)

        return updated

    def provision_initial_admin_from_env(self) -> UserResponse | None:
        """Provision an initial ADMIN user if env vars are set and user does not exist."""
        username = os.environ.get("AGENTSHIELD_ADMIN_USERNAME")
        password = os.environ.get("AGENTSHIELD_ADMIN_PASSWORD")
        if not username or not password:
            return None
        if len(password) < 8:
            raise ValueError(
                "AGENTSHIELD_ADMIN_PASSWORD must be at least 8 characters long."
            )

        if self._database.get_user_by_username(username) is not None:
            return None

        now = datetime.now(timezone.utc)
        user_id = uuid4()
        password_hash = hash_password(password)
        with self._database.atomic_transaction() as conn:
            admin = self._database.create_user_in_tx(
                conn,
                user_id=user_id,
                username=username,
                password_hash=password_hash,
                role=UserRole.ADMIN,
                agent_id=None,
                is_active=True,
                created_at=now,
            )
            audit_entry = self._audit_service.build_event(
                event_type=AuditEventType.AUTH_REGISTERED,
                agent_id=username,
                requested_by="system-bootstrap",
                contract_id=None,
                contract_version=None,
                action_name=None,
                decision=None,
                contract_status=None,
                reason="Initial ADMIN account provisioned from environment.",
                metadata={"user_id": str(user_id), "role": UserRole.ADMIN.value},
                timestamp=now,
            )
            self._audit_service.record_event(audit_entry, conn=conn)
        return admin
