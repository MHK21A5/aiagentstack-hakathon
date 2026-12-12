"""One-time SQLite remediation script for duplicate user agent_id records.

Usage:
    Dry-run (read-only validation, no writes):
        python -m app.db.remediate_duplicate_agent_id --dry-run

    Apply remediation atomically:
        python -m app.db.remediate_duplicate_agent_id --apply
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB_PATH = Path("data/agentshield.db")
TARGET_USER_ID = "92269e6d-d46a-4e26-a4fd-55f5a1a720ba"
TARGET_USERNAME = "baha"
NEW_AGENT_ID = "agent-baha"
PRESERVED_USERNAME = "baha123"
PRESERVED_CONTRACT_ID = "3462ddf3-d452-420d-9023-af1c8d0ee5ca"
PRESERVED_EXECUTION_ID = "7320fd1f-46d4-4b08-ba1c-782b0a10780e"

_REQUIRED_TABLES = ("users", "contracts", "executions", "approvals", "audit_logs")


class PreconditionError(RuntimeError):
    """Raised when any database precondition or post-check fails."""


def _table_count(conn: sqlite3.Connection, table_name: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
    return int(row[0])


def _run_preconditions(conn: sqlite3.Connection) -> dict[str, object]:
    """Validate all remediation preconditions without leaking sensitive values."""
    existing_tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    missing_tables = [t for t in _REQUIRED_TABLES if t not in existing_tables]
    if missing_tables:
        raise PreconditionError(f"Missing required tables: {', '.join(missing_tables)}")

    baha_rows = conn.execute(
        """
        SELECT user_id, username, role, agent_id, is_active
        FROM users
        WHERE user_id = ? AND username = ?
        """,
        (TARGET_USER_ID, TARGET_USERNAME),
    ).fetchall()
    if len(baha_rows) != 1:
        raise PreconditionError(
            f"Expected exactly 1 user row for username='{TARGET_USERNAME}' "
            f"and user_id='{TARGET_USER_ID}', found {len(baha_rows)}."
        )
    baha_row = baha_rows[0]
    if baha_row["role"] != "AGENT":
        raise PreconditionError(f"Expected target user '{TARGET_USERNAME}' to have role AGENT.")
    if baha_row["agent_id"] == NEW_AGENT_ID:
        raise PreconditionError(
            f"Target user '{TARGET_USERNAME}' already has agent_id='{NEW_AGENT_ID}'."
        )

    baha123_rows = conn.execute(
        """
        SELECT user_id, username, role, agent_id, is_active
        FROM users
        WHERE username = ?
        """,
        (PRESERVED_USERNAME,),
    ).fetchall()
    if len(baha123_rows) != 1:
        raise PreconditionError(
            f"Expected exactly 1 user row for '{PRESERVED_USERNAME}', found {len(baha123_rows)}."
        )
    baha123_row = baha123_rows[0]
    if not baha123_row["agent_id"]:
        raise PreconditionError(f"User '{PRESERVED_USERNAME}' has null/empty agent_id.")
    if baha_row["agent_id"] != baha123_row["agent_id"]:
        raise PreconditionError(
            f"Users '{TARGET_USERNAME}' and '{PRESERVED_USERNAME}' do not currently share the same agent_id."
        )

    collision_rows = conn.execute(
        "SELECT user_id, username FROM users WHERE agent_id = ?",
        (NEW_AGENT_ID,),
    ).fetchall()
    if collision_rows:
        raise PreconditionError(
            f"agent_id '{NEW_AGENT_ID}' is already assigned to another user."
        )

    # Confirm no other duplicate non-null agent_id groups remain after fixing baha
    duplicate_groups = conn.execute(
        """
        SELECT agent_id, COUNT(*) AS cnt
        FROM users
        WHERE agent_id IS NOT NULL
        GROUP BY agent_id
        HAVING COUNT(*) > 1
        """
    ).fetchall()
    if len(duplicate_groups) != 1 or int(duplicate_groups[0]["cnt"]) != 2:
        raise PreconditionError(
            "Unexpected duplicate agent_id groups exist in users; manual review required before indexing."
        )

    baha_contract_count = int(
        conn.execute(
            "SELECT COUNT(*) FROM contracts WHERE requested_by = ?",
            (TARGET_USERNAME,),
        ).fetchone()[0]
    )
    if baha_contract_count != 0:
        raise PreconditionError(
            f"Expected 0 contracts with requested_by='{TARGET_USERNAME}', found {baha_contract_count}."
        )

    # Verify the preserved baha123 contract and execution directly (never inferring from shared agent_id)
    preserved_contract = conn.execute(
        """
        SELECT contract_id, requested_by, status, version, digest, agent_json
        FROM contracts
        WHERE contract_id = ? AND requested_by = ?
        """,
        (PRESERVED_CONTRACT_ID, PRESERVED_USERNAME),
    ).fetchone()
    if preserved_contract is None:
        raise PreconditionError(
            f"Expected preserved contract '{PRESERVED_CONTRACT_ID}' for '{PRESERVED_USERNAME}' was not found."
        )

    preserved_execution = conn.execute(
        """
        SELECT execution_id, contract_id, status
        FROM executions
        WHERE execution_id = ? AND contract_id = ?
        """,
        (PRESERVED_EXECUTION_ID, PRESERVED_CONTRACT_ID),
    ).fetchone()
    if preserved_execution is None:
        raise PreconditionError(
            f"Expected preserved execution '{PRESERVED_EXECUTION_ID}' for contract '{PRESERVED_CONTRACT_ID}' was not found."
        )

    return {
        "baha_user_id": str(baha_row["user_id"]),
        "baha123_user_id": str(baha123_row["user_id"]),
        "preserved_agent_id": str(baha123_row["agent_id"]),
        "preserved_contract_status": str(preserved_contract["status"]),
        "preserved_contract_version": int(preserved_contract["version"]),
        "preserved_contract_digest": str(preserved_contract["digest"]),
        "preserved_contract_agent_json": str(preserved_contract["agent_json"]),
        "preserved_execution_status": str(preserved_execution["status"]),
        "contracts_count": _table_count(conn, "contracts"),
        "executions_count": _table_count(conn, "executions"),
        "approvals_count": _table_count(conn, "approvals"),
        "audit_logs_count": _table_count(conn, "audit_logs"),
    }


def _print_check_summary(mode_label: str, db_path: Path, state: dict[str, object]) -> None:
    print(f"[{mode_label}] Target database: {db_path}")
    print(
        f"[PASS] Target user verified: username={TARGET_USERNAME}, user_id={state['baha_user_id']}"
    )
    print(
        f"[PASS] Preserved user verified: username={PRESERVED_USERNAME}, user_id={state['baha123_user_id']}"
    )
    print(f"[PASS] New agent_id '{NEW_AGENT_ID}' is unassigned and available.")
    print(f"[PASS] Contracts where requested_by='{TARGET_USERNAME}': 0")
    print(
        f"[PASS] Preserved {PRESERVED_USERNAME} contract verified: "
        f"contract_id={PRESERVED_CONTRACT_ID}, status={state['preserved_contract_status']}, "
        f"version={state['preserved_contract_version']}"
    )
    print(
        f"[PASS] Preserved {PRESERVED_USERNAME} execution verified: "
        f"execution_id={PRESERVED_EXECUTION_ID}, status={state['preserved_execution_status']}"
    )
    print(
        "[PASS] Table row counts snapshot: "
        f"contracts={state['contracts_count']}, executions={state['executions_count']}, "
        f"approvals={state['approvals_count']}, audit_logs={state['audit_logs_count']}"
    )


def run_dry_run(db_path: Path) -> int:
    """Inspect preconditions strictly read-only without modifying the database."""
    if not db_path.is_file():
        print(f"[FAIL] Database file not found: {db_path}", file=sys.stderr)
        return 1

    ro_uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(ro_uri, uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        state = _run_preconditions(conn)
    except PreconditionError as exc:
        print(f"[FAIL] Precondition check failed: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    _print_check_summary("DRY-RUN", db_path, state)
    print("[DRY-RUN] All preconditions passed. Database was opened read-only and NOT modified.")
    print(
        "[DRY-RUN] Planned atomic actions when executed with --apply:\n"
        f"  1. UPDATE users SET agent_id = '{NEW_AGENT_ID}' "
        f"WHERE user_id = '{TARGET_USER_ID}' AND username = '{TARGET_USERNAME}'\n"
        "  2. CREATE UNIQUE INDEX IF NOT EXISTS idx_users_agent_id_unique "
        "ON users(agent_id) WHERE agent_id IS NOT NULL"
    )
    return 0


def run_apply(db_path: Path) -> int:
    """Execute the one-time atomic SQLite remediation inside BEGIN IMMEDIATE."""
    if not db_path.is_file():
        print(f"[FAIL] Database file not found: {db_path}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(db_path, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 30000;")
        conn.execute("BEGIN IMMEDIATE;")

        state = _run_preconditions(conn)

        cursor = conn.execute(
            """
            UPDATE users
            SET agent_id = ?
            WHERE user_id = ? AND username = ?
            """,
            (NEW_AGENT_ID, TARGET_USER_ID, TARGET_USERNAME),
        )
        if cursor.rowcount != 1:
            raise PreconditionError(
                f"Expected to update exactly 1 row in users, updated {cursor.rowcount}."
            )

        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_agent_id_unique
            ON users(agent_id) WHERE agent_id IS NOT NULL;
            """
        )

        # Post-update invariants checked inside the transaction before commit
        updated_baha = conn.execute(
            "SELECT agent_id FROM users WHERE user_id = ? AND username = ?",
            (TARGET_USER_ID, TARGET_USERNAME),
        ).fetchone()
        if updated_baha is None or updated_baha["agent_id"] != NEW_AGENT_ID:
            raise PreconditionError("Post-update verification failed for target user agent_id.")

        preserved_user = conn.execute(
            "SELECT agent_id FROM users WHERE username = ?",
            (PRESERVED_USERNAME,),
        ).fetchone()
        if (
            preserved_user is None
            or preserved_user["agent_id"] != state["preserved_agent_id"]
        ):
            raise PreconditionError("Post-update verification failed: preserved user agent_id changed.")

        post_contract = conn.execute(
            """
            SELECT status, version, digest, agent_json
            FROM contracts
            WHERE contract_id = ? AND requested_by = ?
            """,
            (PRESERVED_CONTRACT_ID, PRESERVED_USERNAME),
        ).fetchone()
        if (
            post_contract is None
            or str(post_contract["status"]) != state["preserved_contract_status"]
            or int(post_contract["version"]) != state["preserved_contract_version"]
            or str(post_contract["digest"]) != state["preserved_contract_digest"]
            or str(post_contract["agent_json"]) != state["preserved_contract_agent_json"]
        ):
            raise PreconditionError("Post-update verification failed: preserved contract altered.")

        post_execution = conn.execute(
            "SELECT status FROM executions WHERE execution_id = ? AND contract_id = ?",
            (PRESERVED_EXECUTION_ID, PRESERVED_CONTRACT_ID),
        ).fetchone()
        if (
            post_execution is None
            or str(post_execution["status"]) != state["preserved_execution_status"]
        ):
            raise PreconditionError("Post-update verification failed: preserved execution altered.")

        for table_name, expected_key in (
            ("contracts", "contracts_count"),
            ("executions", "executions_count"),
            ("approvals", "approvals_count"),
            ("audit_logs", "audit_logs_count"),
        ):
            if _table_count(conn, table_name) != state[expected_key]:
                raise PreconditionError(
                    f"Post-update verification failed: {table_name} row count changed."
                )

        idx_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'idx_users_agent_id_unique'"
        ).fetchone()
        if idx_exists is None:
            raise PreconditionError("Unique index idx_users_agent_id_unique was not created.")

        conn.execute("COMMIT;")
    except Exception as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        print(f"[FAIL] Migration rolled back cleanly: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    _print_check_summary("APPLIED", db_path, state)
    print(f"[APPLIED] Updated '{TARGET_USERNAME}' agent_id to '{NEW_AGENT_ID}' and created idx_users_agent_id_unique.")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="One-time SQLite remediation for duplicate user agent_id records."
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to SQLite database (default: data/agentshield.db).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all precondition checks read-only without modifying the database (default).",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Execute the remediation atomically inside a BEGIN IMMEDIATE transaction.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply:
        return run_apply(args.db_path)
    return run_dry_run(args.db_path)


if __name__ == "__main__":
    raise SystemExit(main())
