"""SQLite persistence layer for AgentShield contracts."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from app.schemas.v1.approvals import ApprovalResponse
from app.schemas.v1.audit import AuditLogEntry
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractResponse, ContractStatus
from app.schemas.v1.executions import ExecutionResponse, ExecutionStatus

DEFAULT_DB_PATH = Path("data/agentshield.db")

_CREATE_CONTRACTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS contracts (
    contract_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    agent_json TEXT NOT NULL,
    action_json TEXT NOT NULL,
    constraints_json TEXT NOT NULL,
    policy_decision TEXT NOT NULL,
    digest TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""

_CREATE_APPROVALS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL,
    contract_version INTEGER NOT NULL,
    digest TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('APPROVE', 'REJECT')),
    approval_status TEXT NOT NULL CHECK (
        approval_status IN ('PENDING', 'APPROVED', 'REJECTED', 'REVOKED', 'EXPIRED')
    ),
    created_at TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    FOREIGN KEY (contract_id) REFERENCES contracts(contract_id),
    UNIQUE (contract_id, contract_version)
);
"""

_CREATE_AUTHORITY_CLAIMS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS authority_claims (
    action_id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL,
    contract_version INTEGER NOT NULL,
    tool TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('read', 'write')),
    arguments_digest TEXT NOT NULL,
    claimed_at TEXT NOT NULL,
    FOREIGN KEY (contract_id) REFERENCES contracts(contract_id)
);
"""

_CREATE_USERS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('AGENT', 'APPROVER', 'ADMIN', 'AUDITOR')),
    agent_id TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
"""

_CREATE_PROPOSER_AGENTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS proposer_agents (
    agent_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

_CREATE_AGENT_PROPOSAL_RATE_LIMITS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS agent_proposal_rate_limits (
    user_key TEXT PRIMARY KEY,
    last_requested_at REAL NOT NULL
);
"""

_CREATE_AUDIT_LOGS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS audit_logs (
    event_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    contract_id TEXT,
    contract_version INTEGER,
    action_name TEXT,
    decision TEXT CHECK (decision IS NULL OR decision IN ('ALLOW', 'REVIEW', 'BLOCK')),
    contract_status TEXT,
    approval_status TEXT,
    execution_status TEXT,
    reason TEXT NOT NULL,
    metadata_json TEXT
);
"""

_CREATE_EXECUTIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS executions (
    execution_id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL,
    contract_version INTEGER NOT NULL,
    digest TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    action_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'NOT_STARTED',
            'PENDING',
            'RUNNING',
            'SUCCEEDED',
            'FAILED',
            'BLOCKED',
            'UNKNOWN'
        )
    ),
    result_json TEXT,
    error_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (contract_id) REFERENCES contracts(contract_id)
);
"""

_CREATE_INDEXES_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_users_username ON users (username);",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_agent_id_unique ON users (agent_id) WHERE agent_id IS NOT NULL;",
    "CREATE INDEX IF NOT EXISTS idx_contracts_status ON contracts (status);",
    "CREATE INDEX IF NOT EXISTS idx_executions_contract_id ON executions (contract_id);",
    "CREATE INDEX IF NOT EXISTS idx_executions_agent_id ON executions (agent_id);",
    "CREATE INDEX IF NOT EXISTS idx_executions_status ON executions (status);",
    "CREATE INDEX IF NOT EXISTS idx_approvals_contract_id ON approvals (contract_id);",
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs (timestamp);",
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_agent_id ON audit_logs (agent_id);",
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_action_name ON audit_logs (action_name);",
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_decision ON audit_logs (decision);",
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_contract_id ON audit_logs (contract_id);",
)

_CREATE_AUDIT_TRIGGERS_SQL = (
    """
    CREATE TRIGGER IF NOT EXISTS prevent_audit_logs_update
    BEFORE UPDATE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is append-only: updates are forbidden');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS prevent_audit_logs_delete
    BEFORE DELETE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is append-only: deletes are forbidden');
    END;
    """,
)


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve SQLite database path from explicit argument or environment."""
    if db_path is not None:
        return Path(db_path)
    env_path = os.environ.get("AGENTSHIELD_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


class ContractDatabase:
    """Parameterized SQLite storage for validated ContractResponse records."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = resolve_db_path(db_path)

    @property
    def db_path(self) -> Path:
        """Return the configured SQLite file path."""
        return self._db_path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Open a short-lived SQLite connection and guarantee closure."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @contextmanager
    def atomic_transaction(self) -> Iterator[sqlite3.Connection]:
        """Open an immediate write transaction with guaranteed commit or rollback."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("BEGIN IMMEDIATE;")
        try:
            yield conn
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        else:
            if conn.in_transaction:
                conn.execute("COMMIT;")
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create required database tables, indexes, and triggers idempotently."""
        with self._connection() as conn:
            conn.execute(_CREATE_USERS_TABLE_SQL)
            conn.execute(_CREATE_CONTRACTS_TABLE_SQL)
            conn.execute(_CREATE_APPROVALS_TABLE_SQL)
            conn.execute(_CREATE_AUTHORITY_CLAIMS_TABLE_SQL)
            conn.execute(_CREATE_EXECUTIONS_TABLE_SQL)
            conn.execute(_CREATE_AUDIT_LOGS_TABLE_SQL)
            conn.execute(_CREATE_PROPOSER_AGENTS_TABLE_SQL)
            conn.execute(_CREATE_AGENT_PROPOSAL_RATE_LIMITS_TABLE_SQL)
            for index_sql in _CREATE_INDEXES_SQL:
                conn.execute(index_sql)
            for trigger_sql in _CREATE_AUDIT_TRIGGERS_SQL:
                conn.execute(trigger_sql)

    def count_enabled_proposers_in_tx(self, conn: sqlite3.Connection) -> int:
        row = conn.execute(
            "SELECT COUNT(*) FROM proposer_agents WHERE enabled = 1"
        ).fetchone()
        return int(row[0])

    def insert_proposer_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        agent_id: UUID,
        name: str,
        provider_id: str,
        created_by: str,
        created_at: datetime,
    ) -> dict[str, Any]:
        created_at_utc = created_at.astimezone(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO proposer_agents (
                agent_id, name, provider_id, enabled, created_by, created_at
            ) VALUES (?, ?, ?, 1, ?, ?)
            """,
            (str(agent_id), name, provider_id, created_by, created_at_utc),
        )
        return {
            "agent_id": str(agent_id),
            "name": name,
            "provider_id": provider_id,
            "enabled": True,
            "created_by": created_by,
            "created_at": created_at_utc,
        }

    def get_proposer(self, agent_id: UUID | str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT agent_id, name, provider_id, enabled, created_by, created_at
                FROM proposer_agents WHERE agent_id = ?
                """,
                (str(agent_id),),
            ).fetchone()
        return self._row_to_proposer(row) if row is not None else None

    def list_proposers(self, *, enabled_only: bool = False) -> list[dict[str, Any]]:
        where = "WHERE enabled = 1" if enabled_only else ""
        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT agent_id, name, provider_id, enabled, created_by, created_at
                FROM proposer_agents {where}
                ORDER BY created_at, agent_id
                """
            ).fetchall()
        return [self._row_to_proposer(row) for row in rows]

    def update_proposer_enabled_in_tx(
        self, conn: sqlite3.Connection, *, agent_id: UUID, enabled: bool
    ) -> None:
        conn.execute(
            "UPDATE proposer_agents SET enabled = ? WHERE agent_id = ?",
            (1 if enabled else 0, str(agent_id)),
        )

    def consume_agent_proposal_rate_limit(
        self, *, user_key: str, now: float, interval_seconds: float = 5.0
    ) -> bool:
        """Atomically permit one request per user and interval across app workers."""
        with self.atomic_transaction() as conn:
            row = conn.execute(
                "SELECT last_requested_at FROM agent_proposal_rate_limits WHERE user_key = ?",
                (user_key,),
            ).fetchone()
            if row is not None and now - float(row["last_requested_at"]) < interval_seconds:
                return False
            conn.execute(
                """
                INSERT INTO agent_proposal_rate_limits (user_key, last_requested_at)
                VALUES (?, ?)
                ON CONFLICT(user_key) DO UPDATE SET last_requested_at=excluded.last_requested_at
                """,
                (user_key, now),
            )
            return True

    @staticmethod
    def _row_to_proposer(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "agent_id": str(row["agent_id"]),
            "name": str(row["name"]),
            "provider_id": str(row["provider_id"]),
            "enabled": bool(row["enabled"]),
            "created_by": str(row["created_by"]),
            "created_at": str(row["created_at"]),
        }

    def save_contract(
        self,
        contract: ContractResponse,
        *,
        requested_by: str,
    ) -> None:
        """Persist a validated contract record using parameterized SQL."""
        with self._connection() as conn:
            self.save_contract_in_tx(conn, contract, requested_by=requested_by)

    def save_contract_in_tx(
        self,
        conn: sqlite3.Connection,
        contract: ContractResponse,
        *,
        requested_by: str,
    ) -> None:
        """Persist a validated contract record inside an active transaction."""
        created_at_utc = contract.created_at.astimezone(timezone.utc).isoformat()
        expires_at_utc = contract.expires_at.astimezone(timezone.utc).isoformat()

        conn.execute(
            """
            INSERT INTO contracts (
                contract_id,
                version,
                status,
                requested_by,
                agent_json,
                action_json,
                constraints_json,
                policy_decision,
                digest,
                created_at,
                expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(contract.contract_id),
                contract.version,
                contract.status.value,
                requested_by,
                contract.agent.model_dump_json(),
                contract.action.model_dump_json(),
                contract.constraints.model_dump_json(),
                contract.policy_decision.value,
                contract.digest,
                created_at_utc,
                expires_at_utc,
            ),
        )

    def get_contract_requested_by_in_tx(
        self,
        conn: sqlite3.Connection,
        contract_id: UUID,
    ) -> str | None:
        """Retrieve the server-stored requested_by principal for a contract."""
        row = conn.execute(
            "SELECT requested_by FROM contracts WHERE contract_id = ?",
            (str(contract_id),),
        ).fetchone()
        if row is None:
            return None
        return str(row["requested_by"])

    def get_contract(self, contract_id: UUID) -> ContractResponse | None:
        """Retrieve and validate a single contract by UUID, or return None."""
        with self._connection() as conn:
            return self.get_contract_in_tx(conn, contract_id)

    def get_contract_in_tx(
        self,
        conn: sqlite3.Connection,
        contract_id: UUID,
    ) -> ContractResponse | None:
        """Retrieve and validate a contract inside an active transaction."""
        row = conn.execute(
            """
            SELECT
                contract_id,
                version,
                status,
                agent_json,
                action_json,
                constraints_json,
                policy_decision,
                digest,
                created_at,
                expires_at
            FROM contracts
            WHERE contract_id = ?
            """,
            (str(contract_id),),
        ).fetchone()

        if row is None:
            return None
        return self._row_to_contract(row)

    def get_approval(self, approval_id: UUID) -> ApprovalResponse | None:
        """Retrieve and validate a single approval record by UUID, or return None."""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT
                    a.approval_id,
                    a.contract_id,
                    a.contract_version,
                    a.digest,
                    a.decision,
                    a.approval_status,
                    c.status AS contract_status,
                    a.created_at,
                    a.decided_at
                FROM approvals a
                JOIN contracts c ON a.contract_id = c.contract_id
                WHERE a.approval_id = ?
                """,
                (str(approval_id),),
            ).fetchone()

        if row is None:
            return None
        return self._row_to_approval(row)

    def get_approval_for_contract(
        self,
        contract_id: UUID,
        contract_version: int,
    ) -> ApprovalResponse | None:
        """Retrieve an approval record for a specific contract ID and version."""
        with self._connection() as conn:
            return self.get_approval_for_contract_in_tx(conn, contract_id, contract_version)

    def get_approval_for_contract_in_tx(
        self,
        conn: sqlite3.Connection,
        contract_id: UUID,
        contract_version: int,
    ) -> ApprovalResponse | None:
        """Check for an existing approval inside an active transaction."""
        row = conn.execute(
            """
            SELECT
                a.approval_id,
                a.contract_id,
                a.contract_version,
                a.digest,
                a.decision,
                a.approval_status,
                c.status AS contract_status,
                a.created_at,
                a.decided_at
            FROM approvals a
            JOIN contracts c ON a.contract_id = c.contract_id
            WHERE a.contract_id = ? AND a.contract_version = ?
            """,
            (str(contract_id), contract_version),
        ).fetchone()

        if row is None:
            return None
        return self._row_to_approval(row)

    def get_authority_claim_in_tx(
        self,
        conn: sqlite3.Connection,
        action_id: str,
    ) -> sqlite3.Row | None:
        """Retrieve a gateway claim while its caller holds the write transaction."""
        return conn.execute(
            "SELECT * FROM authority_claims WHERE action_id = ?",
            (action_id,),
        ).fetchone()

    def insert_authority_claim_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        action_id: str,
        contract_id: UUID,
        contract_version: int,
        tool: str,
        kind: str,
        arguments_digest: str,
        claimed_at: datetime,
    ) -> None:
        """Persist a unique gateway action claim inside the caller's transaction."""
        conn.execute(
            """
            INSERT INTO authority_claims (
                action_id, contract_id, contract_version, tool, kind,
                arguments_digest, claimed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                action_id,
                str(contract_id),
                contract_version,
                tool,
                kind,
                arguments_digest,
                claimed_at.astimezone(timezone.utc).isoformat(),
            ),
        )

    def insert_approval_in_tx(
        self,
        conn: sqlite3.Connection,
        approval: ApprovalResponse,
    ) -> None:
        """Insert an immutable approval decision inside an active transaction."""
        created_at_utc = approval.created_at.astimezone(timezone.utc).isoformat()
        decided_at_utc = approval.decided_at.astimezone(timezone.utc).isoformat()

        conn.execute(
            """
            INSERT INTO approvals (
                approval_id,
                contract_id,
                contract_version,
                digest,
                decision,
                approval_status,
                created_at,
                decided_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(approval.approval_id),
                str(approval.contract_id),
                approval.contract_version,
                approval.digest,
                approval.decision.value,
                approval.approval_status.value,
                created_at_utc,
                decided_at_utc,
            ),
        )

    def update_contract_status_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        contract_id: UUID,
        expected_version: int,
        expected_status: ContractStatus,
        new_status: ContractStatus,
    ) -> int:
        """Atomically transition a contract status when version and current status match."""
        cursor = conn.execute(
            """
            UPDATE contracts
            SET status = ?
            WHERE contract_id = ? AND version = ? AND status = ?
            """,
            (
                new_status.value,
                str(contract_id),
                expected_version,
                expected_status.value,
            ),
        )
        return cursor.rowcount

    def list_contracts(self, *, agent_id: str | None = None) -> list[ContractResponse]:
        """Retrieve and validate persisted contracts, optionally filtered by agent_id."""
        with self._connection() as conn:
            if agent_id is not None:
                rows = conn.execute(
                    """
                    SELECT
                        contract_id,
                        version,
                        status,
                        agent_json,
                        action_json,
                        constraints_json,
                        policy_decision,
                        digest,
                        created_at,
                        expires_at
                    FROM contracts
                    WHERE json_extract(agent_json, '$.agent_id') = ?
                    ORDER BY created_at DESC, contract_id ASC
                    """,
                    (agent_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT
                        contract_id,
                        version,
                        status,
                        agent_json,
                        action_json,
                        constraints_json,
                        policy_decision,
                        digest,
                        created_at,
                        expires_at
                    FROM contracts
                    ORDER BY created_at DESC, contract_id ASC
                    """
                ).fetchall()

        return [self._row_to_contract(row) for row in rows]

    def insert_audit_log(self, entry: AuditLogEntry) -> None:
        """Append an immutable audit log entry."""
        with self._connection() as conn:
            self.insert_audit_log_in_tx(conn, entry)

    def insert_audit_log_in_tx(
        self,
        conn: sqlite3.Connection,
        entry: AuditLogEntry,
    ) -> None:
        """Append an immutable audit log entry inside an active transaction."""
        timestamp_utc = entry.timestamp.astimezone(timezone.utc).isoformat()
        metadata_json = (
            json.dumps(entry.metadata, sort_keys=True, separators=(",", ":"))
            if entry.metadata is not None
            else None
        )

        conn.execute(
            """
            INSERT INTO audit_logs (
                event_id,
                timestamp,
                event_type,
                agent_id,
                requested_by,
                contract_id,
                contract_version,
                action_name,
                decision,
                contract_status,
                approval_status,
                execution_status,
                reason,
                metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(entry.event_id),
                timestamp_utc,
                entry.event_type.value,
                entry.agent_id,
                entry.requested_by,
                str(entry.contract_id) if entry.contract_id is not None else None,
                entry.contract_version,
                entry.action_name,
                entry.decision.value if entry.decision is not None else None,
                entry.contract_status.value if entry.contract_status is not None else None,
                entry.approval_status.value if entry.approval_status is not None else None,
                entry.execution_status.value if entry.execution_status is not None else None,
                entry.reason,
                metadata_json,
            ),
        )

    def get_audit_log(self, event_id: UUID) -> AuditLogEntry | None:
        """Retrieve a single immutable audit log entry by UUID."""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT
                    event_id,
                    timestamp,
                    event_type,
                    agent_id,
                    requested_by,
                    contract_id,
                    contract_version,
                    action_name,
                    decision,
                    contract_status,
                    approval_status,
                    execution_status,
                    reason,
                    metadata_json
                FROM audit_logs
                WHERE event_id = ?
                """,
                (str(event_id),),
            ).fetchone()

        if row is None:
            return None
        return self._row_to_audit_log(row)

    def list_audit_logs(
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
    ) -> tuple[list[AuditLogEntry], int]:
        """Query audit log entries with optional filters and pagination."""
        clauses: list[str] = []
        params: list[Any] = []

        if agent_id is not None:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if contract_id is not None:
            clauses.append("contract_id = ?")
            params.append(str(contract_id))
        if action_name is not None:
            clauses.append("action_name = ?")
            params.append(action_name)
        if decision is not None:
            clauses.append("decision = ?")
            params.append(decision.value)
        if start_time is not None:
            clauses.append("timestamp >= ?")
            params.append(start_time.astimezone(timezone.utc).isoformat())
        if end_time is not None:
            clauses.append("timestamp <= ?")
            params.append(end_time.astimezone(timezone.utc).isoformat())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._connection() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM audit_logs {where_sql}",
                    tuple(params),
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                SELECT
                    event_id,
                    timestamp,
                    event_type,
                    agent_id,
                    requested_by,
                    contract_id,
                    contract_version,
                    action_name,
                    decision,
                    contract_status,
                    approval_status,
                    execution_status,
                    reason,
                    metadata_json
                FROM audit_logs
                {where_sql}
                ORDER BY timestamp DESC, event_id ASC
                LIMIT ? OFFSET ?
                """,
                tuple([*params, limit, offset]),
            ).fetchall()

        return [self._row_to_audit_log(row) for row in rows], total

    def create_user_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: UUID,
        username: str,
        password_hash: str,
        role: UserRole,
        agent_id: str | None,
        is_active: bool,
        created_at: datetime,
    ) -> UserResponse:
        """Persist a new user record inside an active transaction."""
        created_at_utc = created_at.astimezone(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO users (
                user_id,
                username,
                password_hash,
                role,
                agent_id,
                is_active,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(user_id),
                username,
                password_hash,
                role.value,
                agent_id,
                1 if is_active else 0,
                created_at_utc,
            ),
        )
        return UserResponse(
            user_id=user_id,
            username=username,
            role=role,
            agent_id=agent_id,
            is_active=is_active,
            created_at=created_at.astimezone(timezone.utc),
        )

    def get_user_by_username(self, username: str) -> tuple[UserResponse, str] | None:
        """Fetch a user and their Argon2 password hash by username."""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT user_id, username, password_hash, role, agent_id, is_active, created_at
                FROM users
                WHERE username = ?
                """,
                (username,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_user(row), str(row["password_hash"])

    def get_user_by_id(self, user_id: UUID) -> UserResponse | None:
        """Fetch a public UserResponse by UUID."""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT user_id, username, role, agent_id, is_active, created_at
                FROM users
                WHERE user_id = ?
                """,
                (str(user_id),),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_user(row)

    def get_user_by_agent_id(self, agent_id: str) -> UserResponse | None:
        """Fetch a public UserResponse bound to a given agent_id."""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT user_id, username, role, agent_id, is_active, created_at
                FROM users
                WHERE agent_id = ?
                """,
                (agent_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_user(row)

    def list_users(self) -> list[UserResponse]:
        """List all registered users ordered by creation timestamp."""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT user_id, username, role, agent_id, is_active, created_at
                FROM users
                ORDER BY created_at DESC, username ASC
                """
            ).fetchall()
        return [self._row_to_user(row) for row in rows]

    def update_user_role_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: UUID,
        role: UserRole,
        agent_id: str | None,
    ) -> UserResponse | None:
        """Update a user's RBAC role and agent_id inside an active transaction."""
        cursor = conn.execute(
            """
            UPDATE users
            SET role = ?, agent_id = ?
            WHERE user_id = ?
            """,
            (role.value, agent_id, str(user_id)),
        )
        if cursor.rowcount != 1:
            return None
        row = conn.execute(
            """
            SELECT user_id, username, role, agent_id, is_active, created_at
            FROM users
            WHERE user_id = ?
            """,
            (str(user_id),),
        ).fetchone()
        return self._row_to_user(row) if row is not None else None

    def count_claimed_executions_in_tx(
        self,
        conn: sqlite3.Connection,
        contract_id: UUID,
        contract_version: int,
    ) -> int:
        """Count non-blocked execution claims (including RUNNING and UNKNOWN) for a contract."""
        row = conn.execute(
            """
            SELECT COUNT(*) FROM executions
            WHERE contract_id = ?
              AND contract_version = ?
              AND status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'UNKNOWN')
            """,
            (str(contract_id), contract_version),
        ).fetchone()
        return int(row[0])

    def insert_execution_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        execution: ExecutionResponse,
        contract_version: int,
        digest: str,
        agent_id: str,
        action_name: str,
        created_at: datetime,
    ) -> None:
        """Insert an execution record inside an active transaction."""
        ts = created_at.astimezone(timezone.utc).isoformat()
        result_json = (
            json.dumps(execution.result, sort_keys=True, separators=(",", ":"))
            if execution.result is not None
            else None
        )
        error_json = (
            execution.error.model_dump_json() if execution.error is not None else None
        )
        conn.execute(
            """
            INSERT INTO executions (
                execution_id,
                contract_id,
                contract_version,
                digest,
                agent_id,
                action_name,
                status,
                result_json,
                error_json,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(execution.execution_id),
                str(execution.contract_id),
                contract_version,
                digest,
                agent_id,
                action_name,
                execution.status.value,
                result_json,
                error_json,
                ts,
                ts,
            ),
        )

    def transition_execution_status_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        execution_id: UUID,
        expected_status: ExecutionStatus,
        new_status: ExecutionStatus,
        updated_at: datetime,
    ) -> bool:
        """Atomically transition an execution status only from its expected state."""
        ts = updated_at.astimezone(timezone.utc).isoformat()
        cursor = conn.execute(
            """
            UPDATE executions
            SET status = ?, updated_at = ?
            WHERE execution_id = ? AND status = ?
            """,
            (new_status.value, ts, str(execution_id), expected_status.value),
        )
        return cursor.rowcount == 1

    def update_execution_outcome_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        execution: ExecutionResponse,
        updated_at: datetime,
        expected_statuses: tuple[ExecutionStatus, ...] = (
            ExecutionStatus.PENDING,
            ExecutionStatus.RUNNING,
        ),
    ) -> bool:
        """Update an execution record atomically from an allowed prior state."""
        ts = updated_at.astimezone(timezone.utc).isoformat()
        result_json = (
            json.dumps(execution.result, sort_keys=True, separators=(",", ":"))
            if execution.result is not None
            else None
        )
        error_json = (
            execution.error.model_dump_json() if execution.error is not None else None
        )
        placeholders = ", ".join("?" for _ in expected_statuses)
        cursor = conn.execute(
            f"""
            UPDATE executions
            SET status = ?, result_json = ?, error_json = ?, updated_at = ?
            WHERE execution_id = ? AND status IN ({placeholders})
            """,
            (
                execution.status.value,
                result_json,
                error_json,
                ts,
                str(execution.execution_id),
                *(status_val.value for status_val in expected_statuses),
            ),
        )
        return cursor.rowcount == 1

    def get_execution_with_owner(
        self,
        execution_id: UUID,
    ) -> tuple[ExecutionResponse, str] | None:
        """Retrieve an ExecutionResponse and its owning agent_id by UUID."""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT execution_id, contract_id, status, result_json, error_json, agent_id
                FROM executions
                WHERE execution_id = ?
                """,
                (str(execution_id),),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_execution(row), str(row["agent_id"])

    def list_executions(self, *, agent_id: str | None = None) -> list[ExecutionResponse]:
        """List execution records, optionally filtered by owning agent_id."""
        with self._connection() as conn:
            if agent_id is not None:
                rows = conn.execute(
                    """
                    SELECT execution_id, contract_id, status, result_json, error_json
                    FROM executions
                    WHERE agent_id = ?
                    ORDER BY created_at DESC, execution_id ASC
                    """,
                    (agent_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT execution_id, contract_id, status, result_json, error_json
                    FROM executions
                    ORDER BY created_at DESC, execution_id ASC
                    """
                ).fetchall()
        return [self._row_to_execution(row) for row in rows]

    def list_running_executions(self) -> list[ExecutionResponse]:
        """Retrieve all executions currently in RUNNING state."""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT execution_id, contract_id, status, result_json, error_json
                FROM executions
                WHERE status = 'RUNNING'
                ORDER BY created_at ASC, execution_id ASC
                """
            ).fetchall()
        return [self._row_to_execution(row) for row in rows]

    def list_incomplete_executions(
        self,
        *,
        include_unknown: bool = False,
    ) -> list[ExecutionResponse]:
        """Retrieve PENDING/RUNNING executions (and optionally UNKNOWN) for reconciliation."""
        statuses = (
            ("PENDING", "RUNNING", "UNKNOWN")
            if include_unknown
            else ("PENDING", "RUNNING")
        )
        placeholders = ", ".join("?" for _ in statuses)
        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT execution_id, contract_id, status, result_json, error_json
                FROM executions
                WHERE status IN ({placeholders})
                ORDER BY created_at ASC, execution_id ASC
                """,
                statuses,
            ).fetchall()
        return [self._row_to_execution(row) for row in rows]

    @staticmethod
    def _row_to_execution(row: sqlite3.Row) -> ExecutionResponse:
        """Reconstruct and validate an ExecutionResponse from a SQLite row."""
        return ExecutionResponse.model_validate(
            {
                "execution_id": row["execution_id"],
                "contract_id": row["contract_id"],
                "status": row["status"],
                "result": (
                    json.loads(row["result_json"])
                    if row["result_json"] is not None
                    else None
                ),
                "error": (
                    json.loads(row["error_json"])
                    if row["error_json"] is not None
                    else None
                ),
            }
        )

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> UserResponse:
        """Reconstruct and validate a UserResponse from a SQLite row."""
        return UserResponse.model_validate(
            {
                "user_id": row["user_id"],
                "username": row["username"],
                "role": row["role"],
                "agent_id": row["agent_id"],
                "is_active": bool(row["is_active"]),
                "created_at": row["created_at"],
            }
        )

    @staticmethod
    def _row_to_audit_log(row: sqlite3.Row) -> AuditLogEntry:
        """Reconstruct and validate an AuditLogEntry from a SQLite row."""
        return AuditLogEntry.model_validate(
            {
                "event_id": row["event_id"],
                "timestamp": row["timestamp"],
                "event_type": row["event_type"],
                "agent_id": row["agent_id"],
                "requested_by": row["requested_by"],
                "contract_id": row["contract_id"],
                "contract_version": row["contract_version"],
                "action_name": row["action_name"],
                "decision": row["decision"],
                "contract_status": row["contract_status"],
                "approval_status": row["approval_status"],
                "execution_status": row["execution_status"],
                "reason": row["reason"],
                "metadata": (
                    json.loads(row["metadata_json"])
                    if row["metadata_json"] is not None
                    else None
                ),
            }
        )

    @staticmethod
    def _row_to_approval(row: sqlite3.Row) -> ApprovalResponse:
        """Reconstruct and validate an ApprovalResponse from a SQLite row."""
        return ApprovalResponse.model_validate(
            {
                "approval_id": row["approval_id"],
                "contract_id": row["contract_id"],
                "contract_version": row["contract_version"],
                "digest": row["digest"],
                "decision": row["decision"],
                "approval_status": row["approval_status"],
                "contract_status": row["contract_status"],
                "created_at": row["created_at"],
                "decided_at": row["decided_at"],
            }
        )

    @staticmethod
    def _row_to_contract(row: sqlite3.Row) -> ContractResponse:
        """Reconstruct and validate a ContractResponse from a SQLite row."""
        return ContractResponse.model_validate(
            {
                "contract_id": row["contract_id"],
                "version": row["version"],
                "status": row["status"],
                "agent": json.loads(row["agent_json"]),
                "action": json.loads(row["action_json"]),
                "constraints": json.loads(row["constraints_json"]),
                "policy_decision": row["policy_decision"],
                "digest": row["digest"],
                "created_at": row["created_at"],
                "expires_at": row["expires_at"],
            }
        )
