"""Append-only audit logging service with secret redaction."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from app.db.database import ContractDatabase
from app.schemas.v1.approvals import ApprovalStatus
from app.schemas.v1.audit import (
    AuditEventType,
    AuditLogEntry,
    AuditLogListResponse,
)
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractStatus
from app.schemas.v1.executions import ExecutionStatus

_SENSITIVE_KEY_TOKENS = (
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "token",
    "private_key",
    "kubeconfig",
    "authorization",
    "credential",
)

_SECRET_VALUE_PATTERNS = (
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]+"),
    re.compile(r"\bsk-[A-Za-z0-9]{10,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{10,}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)


class AuditEventNotFoundError(Exception):
    """Raised when an audit log event UUID does not exist."""

    def __init__(self, event_id: UUID) -> None:
        self.event_id = event_id
        super().__init__(f"Audit event '{event_id}' was not found.")


def redact_sensitive_data(value: Any) -> Any:
    """Recursively redact secret-like keys and token patterns from audit data."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_lower = str(key).lower()
            if any(token in key_lower for token in _SENSITIVE_KEY_TOKENS):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = redact_sensitive_data(item)
        return sanitized

    if isinstance(value, list):
        return [redact_sensitive_data(item) for item in value]

    if isinstance(value, str):
        redacted = value
        for pattern in _SECRET_VALUE_PATTERNS:
            redacted = pattern.sub("[REDACTED]", redacted)
        return redacted

    return value


class AuditService:
    """Append-only service for recording and querying immutable audit events."""

    def __init__(self, database: ContractDatabase) -> None:
        self._database = database

    def build_event(
        self,
        *,
        event_type: AuditEventType,
        agent_id: str,
        requested_by: str,
        contract_id: UUID | None,
        contract_version: int | None,
        action_name: str | None,
        decision: PolicyDecision | None,
        contract_status: ContractStatus | None,
        reason: str,
        approval_status: ApprovalStatus | None = None,
        execution_status: ExecutionStatus | None = None,
        metadata: dict[str, Any] | None = None,
        timestamp: datetime | None = None,
    ) -> AuditLogEntry:
        """Construct and validate an immutable AuditLogEntry with secret redaction."""
        sanitized_reason = str(redact_sensitive_data(reason))
        sanitized_metadata = (
            redact_sensitive_data(metadata) if metadata is not None else None
        )
        return AuditLogEntry(
            event_id=uuid4(),
            timestamp=timestamp or datetime.now(timezone.utc),
            event_type=event_type,
            agent_id=agent_id,
            requested_by=requested_by,
            contract_id=contract_id,
            contract_version=contract_version,
            action_name=action_name,
            decision=decision,
            contract_status=contract_status,
            approval_status=approval_status,
            execution_status=execution_status,
            reason=sanitized_reason,
            metadata=sanitized_metadata,
        )

    def record_event(
        self,
        entry: AuditLogEntry,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> AuditLogEntry:
        """Persist an audit event, optionally within an active DB transaction."""
        if conn is not None:
            self._database.insert_audit_log_in_tx(conn, entry)
        else:
            self._database.insert_audit_log(entry)
        return entry

    def list_events(
        self,
        *,
        agent_id: str | None = None,
        contract_id: UUID | None = None,
        action_name: str | None = None,
        decision: PolicyDecision | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AuditLogListResponse:
        """Query audit events with optional filters and pagination."""
        items, total = self._database.list_audit_logs(
            agent_id=agent_id,
            contract_id=contract_id,
            action_name=action_name,
            decision=decision,
            start_time=start_time,
            end_time=end_time,
            limit=limit,
            offset=offset,
        )
        return AuditLogListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_event(self, event_id: UUID) -> AuditLogEntry:
        """Retrieve a single audit event by UUID or raise AuditEventNotFoundError."""
        entry = self._database.get_audit_log(event_id)
        if entry is None:
            raise AuditEventNotFoundError(event_id)
        return entry
