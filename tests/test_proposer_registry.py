from __future__ import annotations

import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.db.database import ContractDatabase
from app.main import app
from app.schemas.v1.audit import AuditEventType
from tests.conftest import get_test_admin_headers


PROVIDERS = [
    {"id": "rules-test", "kind": "rules"},
    {
        "id": "ollama-test",
        "kind": "ollama",
        "base_url": "http://ollama:11434",
        "model": "test-model",
    },
    {
        "id": "freemodel-test",
        "kind": "openai_compat",
        "base_url": "https://provider.invalid/v1",
        "model": "selected-model",
        "api_key_env": "REGISTRY_TEST_API_KEY",
    },
]


def _set_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_PROVIDERS_JSON", json.dumps(PROVIDERS))
    monkeypatch.setenv("REGISTRY_TEST_API_KEY", "TEST-ONLY-FAKE-KEY")


def _create(client: TestClient, headers: dict[str, str], index: int = 0):
    return client.post(
        "/api/v1/proposers",
        headers=headers,
        json={"name": f"Proposer {index}", "provider_id": "ollama-test"},
    )


def _agent_headers(client: TestClient, username: str = "proposer-agent") -> dict[str, str]:
    registered = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "StrongPassword123!"},
    )
    assert registered.status_code == 201
    logged_in = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "StrongPassword123!"},
    )
    assert logged_in.status_code == 200
    return {"Authorization": f"Bearer {logged_in.json()['access_token']}"}


def test_provider_catalog_exposes_metadata_and_key_presence_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_config(monkeypatch)
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        response = client.get("/api/v1/proposers/providers", headers=admin)

    assert response.status_code == 200
    body = response.json()
    assert body == [
        {"id": "rules-test", "kind": "rules", "model": "rules-v1", "key_configured": False},
        {"id": "ollama-test", "kind": "ollama", "model": "test-model", "key_configured": False},
        {
            "id": "freemodel-test",
            "kind": "openai_compat",
            "model": "selected-model",
            "key_configured": True,
        },
    ]
    serialized = response.text
    assert "base_url" not in serialized and "provider.invalid" not in serialized
    assert "api_key_env" not in serialized and "TEST-ONLY-FAKE-KEY" not in serialized


def test_registry_auth_roles_and_denial_audit(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_config(monkeypatch)
    with TestClient(app) as client:
        assert client.get("/api/v1/proposers/providers").status_code == 401
        assert client.get("/api/v1/proposers").status_code == 401
        assert client.post(
            "/api/v1/proposers", json={"name": "x", "provider_id": "ollama-test"}
        ).status_code == 401

        admin = get_test_admin_headers(client)
        agent = _agent_headers(client)
        assert client.get("/api/v1/proposers", headers=agent).status_code == 200
        assert client.get("/api/v1/proposers/providers", headers=agent).status_code == 403
        assert _create(client, agent).status_code == 403
        audit = client.get("/api/v1/audit-logs", headers=admin).json()["items"]
        denied = [row for row in audit if row["event_type"] == AuditEventType.AUTHORIZATION_DENIED.value]
        assert len(denied) >= 2


def test_registration_unknown_provider_and_untrusted_fields_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_config(monkeypatch)
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        unknown = client.post(
            "/api/v1/proposers",
            headers=admin,
            json={"name": "Unknown provider", "provider_id": "not-configured"},
        )
        assert unknown.status_code == 422
        assert unknown.json()["detail"]["code"] == "PROVIDER_NOT_CONFIGURED"
        extra = client.post(
            "/api/v1/proposers",
            headers=admin,
            json={
                "name": "No URL fields",
                "provider_id": "ollama-test",
                "base_url": "http://attacker.invalid",
                "api_key": "TEST-ONLY-FAKE-KEY",
            },
        )
        assert extra.status_code == 422
        assert "TEST-ONLY-FAKE-KEY" not in extra.text
        assert client.get("/api/v1/proposers", headers=admin).json() == []


def test_registry_enforces_six_enabled_including_reenable_and_keeps_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_config(monkeypatch)
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        ids: list[str] = []
        for index in range(6):
            created = client.post(
                "/api/v1/proposers",
                headers=admin,
                json={"name": f"Proposer {index}", "provider_id": "ollama-test"},
            )
            assert created.status_code == 201
            ids.append(created.json()["agent_id"])
        overflow = client.post(
            "/api/v1/proposers",
            headers=admin,
            json={"name": "Overflow", "provider_id": "ollama-test"},
        )
        assert overflow.status_code == 409
        assert overflow.json()["detail"]["code"] == "PROPOSER_LIMIT_REACHED"

        disabled = client.patch(
            f"/api/v1/proposers/{ids[0]}", headers=admin, json={"enabled": False}
        )
        assert disabled.status_code == 200 and disabled.json()["enabled"] is False
        replacement = client.post(
            "/api/v1/proposers",
            headers=admin,
            json={"name": "Replacement", "provider_id": "ollama-test"},
        )
        assert replacement.status_code == 201
        blocked_reenable = client.patch(
            f"/api/v1/proposers/{ids[0]}", headers=admin, json={"enabled": True}
        )
        assert blocked_reenable.status_code == 409

        missing = client.patch(
            "/api/v1/proposers/00000000-0000-4000-8000-000000000000",
            headers=admin,
            json={"enabled": False},
        )
        assert missing.status_code == 404
        no_delete = client.delete(f"/api/v1/proposers/{ids[1]}", headers=admin)
        assert no_delete.status_code == 405
        all_rows = client.get("/api/v1/proposers", headers=admin).json()
        assert len(all_rows) == 7
        assert sum(row["enabled"] for row in all_rows) == 6
        assert any(row["agent_id"] == ids[0] and not row["enabled"] for row in all_rows)

        audit = client.get("/api/v1/audit-logs", headers=admin).json()["items"]
        event_types = {row["event_type"] for row in audit}
        assert AuditEventType.PROPOSER_CREATED.value in event_types
        assert AuditEventType.PROPOSER_DISABLED.value in event_types


def test_database_registry_initialization_is_idempotent(isolated_test_database) -> None:
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    database.init_db()
    with database._connection() as conn:
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='proposer_agents'"
        ).fetchone()
    assert table is not None


def test_route_uuid_shape_is_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_config(monkeypatch)
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        response = client.patch(
            "/api/v1/proposers/not-a-uuid", headers=admin, json={"enabled": False}
        )
        assert response.status_code == 422
