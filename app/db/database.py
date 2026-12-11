"""SQLite persistence layer for AgentShield contracts."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timezone
from pathlib import Path
from uuid import UUID

from app.schemas.v1.approvals import ApprovalResponse
from app.schemas.v1.contracts import ContractResponse, ContractStatus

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

_CREATE_INDEXES_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_contracts_status ON contracts (status);",
    "CREATE INDEX IF NOT EXISTS idx_approvals_contract_id ON approvals (contract_id);",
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
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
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
        conn = sqlite3.connect(self._db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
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
        """Create required database tables and indexes idempotently."""
        with self._connection() as conn:
            conn.execute(_CREATE_CONTRACTS_TABLE_SQL)
            conn.execute(_CREATE_APPROVALS_TABLE_SQL)
            for index_sql in _CREATE_INDEXES_SQL:
                conn.execute(index_sql)

    def save_contract(
        self,
        contract: ContractResponse,
        *,
        requested_by: str,
    ) -> None:
        """Persist a validated contract record using parameterized SQL."""
        created_at_utc = contract.created_at.astimezone(timezone.utc).isoformat()
        expires_at_utc = contract.expires_at.astimezone(timezone.utc).isoformat()

        with self._connection() as conn:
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

    def list_contracts(self) -> list[ContractResponse]:
        """Retrieve and validate all persisted contracts."""
        with self._connection() as conn:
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
