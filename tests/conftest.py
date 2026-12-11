"""Pytest configuration ensuring importability and isolated SQLite DB per test."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


@pytest.fixture(autouse=True)
def isolated_test_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """Point AGENTSHIELD_DB_PATH to an isolated temporary SQLite file per test."""
    db_path = tmp_path / "test_agentshield.db"
    monkeypatch.setenv("AGENTSHIELD_DB_PATH", str(db_path))
    return db_path
