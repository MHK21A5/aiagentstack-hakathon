"""Pytest configuration ensuring importability and isolated SQLite DB per test."""

from __future__ import annotations

from collections.abc import Iterator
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
) -> Iterator[Path]:
    """Isolate SQLite DB, executor defaults, and cached app adapter per test."""
    from app.main import app

    db_path = tmp_path / "test_agentshield.db"
    monkeypatch.setenv("AGENTSHIELD_DB_PATH", str(db_path))
    monkeypatch.setenv("AGENTSHIELD_ADMIN_USERNAME", "test-admin")
    monkeypatch.setenv("AGENTSHIELD_ADMIN_PASSWORD", "TestAdminPass123!")
    monkeypatch.setenv("AGENTSHIELD_EXECUTOR", "mock")
    monkeypatch.delenv("AGENTSHIELD_K8S_NAMESPACE", raising=False)
    monkeypatch.delenv("AGENTSHIELD_K8S_ALLOWED_NAMESPACES", raising=False)
    monkeypatch.delenv("AGENTSHIELD_K8S_ALLOWED_DEPLOYMENTS", raising=False)
    monkeypatch.delenv("AGENTSHIELD_KUBECONFIG", raising=False)
    monkeypatch.delenv("AGENTSHIELD_KUBE_CONTEXT", raising=False)
    if hasattr(app.state, "execution_adapter"):
        delattr(app.state, "execution_adapter")
    yield db_path
    if hasattr(app.state, "execution_adapter"):
        delattr(app.state, "execution_adapter")


def get_test_admin_headers(client: object) -> dict[str, str]:
    """Log in as the bootstrapped test-admin user and return Bearer headers."""
    resp = client.post(  # type: ignore[attr-defined]
        "/api/v1/auth/login",
        json={"username": "test-admin", "password": "TestAdminPass123!"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
