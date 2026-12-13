from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import agent as agent_module
from app.api.v1 import cluster as cluster_module
from app.db.database import ContractDatabase
from app.main import app
from app.schemas.v1.audit import AuditEventType
from app.services.monitor_authority import MonitorAuthorityService
from app.services.proposers.config import ProviderConfig
from app.services.proposers.providers import RulesProposer
from tests.conftest import get_test_admin_headers


PROVIDER_CONFIG = [
    {
        "id": "mock-model",
        "kind": "openai_compat",
        "base_url": "https://model.invalid/v1",
        "model": "test-model",
        "api_key_env": "PROPOSAL_TEST_KEY",
    }
]


def _setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_PROVIDERS_JSON", json.dumps(PROVIDER_CONFIG))
    monkeypatch.setenv("PROPOSAL_TEST_KEY", "TEST-ONLY-FAKE-KEY")
    monkeypatch.setenv("AGENT_COUNCIL_INCLUDE_RULES", "true")
    monkeypatch.setenv("AGENT_TIMEOUT_SECONDS", "1")


def _evidence(decision: str = "ALLOW") -> dict:
    return {
        "decision": decision,
        "reason_code": "GATEWAY_DENIED" if decision != "ALLOW" else "AUTHORITY_CLAIMED",
        "namespace": "demo",
        "deployment": "demo-app",
        "desired_replicas": 2,
        "ready_replicas": 1,
        "available_replicas": 1,
        "updated_replicas": 1,
        "image": "private.registry.invalid/team/demo-app:v1",
        "rollout_complete": False,
        "pods": [
            {
                "name": "pod-not-sent-to-provider",
                "phase": "Running",
                "restarts": 0,
                "logs": "not-forwarded",
            }
        ],
        "internal_url": "https://gateway.internal.invalid",
    }


def _model_proposal(action: str = "scale_deployment", replicas: int | None = 2) -> dict:
    return {
        "observation": "ready replicas are below desired",
        "proposed_action": action,
        "replicas": replicas,
        "explanation": "advisory suggestion only",
        "confidence": "medium",
    }


def _agent_headers(client: TestClient) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"username": "proposal-agent", "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "proposal-agent", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _register_model_proposer(client: TestClient, admin: dict[str, str]) -> str:
    database: ContractDatabase = client.app.state.database
    actor = database.get_user_by_username("test-admin")[0]
    with database.atomic_transaction() as conn:
        row = database.insert_proposer_in_tx(
            conn,
            agent_id=uuid4(),
            name="Model proposer",
            provider_id="mock-model",
            created_by=actor.username,
            created_at=datetime.now(timezone.utc),
        )
    assert actor is not None
    return str(row["agent_id"])


def _register_another_model_proposer(client: TestClient, name: str) -> str:
    database: ContractDatabase = client.app.state.database
    actor = database.get_user_by_username("test-admin")[0]
    assert actor is not None
    with database.atomic_transaction() as conn:
        row = database.insert_proposer_in_tx(
            conn,
            agent_id=uuid4(),
            name=name,
            provider_id="mock-model",
            created_by=actor.username,
            created_at=datetime.now(timezone.utc),
        )
    return str(row["agent_id"])


def test_proposal_requires_auth_and_wrong_role_is_audited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup(monkeypatch)
    async def available(_database, _user):
        return _evidence()

    monkeypatch.setattr(agent_module, "read_monitor_status_payload", available)
    with TestClient(app) as client:
        assert client.post("/api/v1/agent/proposals", json={"objective": "check"}).status_code == 401
        admin = get_test_admin_headers(client)
        _agent_headers(client)
        user_row = client.get("/api/v1/admin/users", headers=admin).json()
        target = next(row for row in user_row if row["username"] == "proposal-agent")
        assert client.patch(
            f"/api/v1/admin/users/{target['user_id']}/role",
            headers=admin,
            json={"role": "APPROVER"},
        ).status_code == 200
        logged_in = client.post(
            "/api/v1/auth/login",
            json={"username": "proposal-agent", "password": "StrongPassword123!"},
        )
        assert logged_in.status_code == 200
        approver_headers = {"Authorization": f"Bearer {logged_in.json()['access_token']}"}
        forbidden = client.post(
            "/api/v1/agent/proposals",
            headers=approver_headers,
            json={"objective": "check"},
        )
        assert forbidden.status_code == 403
        audit = client.get("/api/v1/audit-logs", headers=admin).json()["items"]
        assert any(row["event_type"] == AuditEventType.AUTHORIZATION_DENIED.value for row in audit)


def test_no_evidence_skips_providers_and_never_calls_write_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup(monkeypatch)
    provider_calls = 0
    reads = 0
    writes = 0

    async def denied(_database, _user):
        nonlocal reads
        reads += 1
        return {**_evidence("BLOCK"), "reason_code": "GATEWAY_DENIED"}

    def no_provider(*_args, **_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        raise AssertionError("provider should not be called")

    class CountingWriter:
        def scale(self, *_args):
            nonlocal writes
            writes += 1

        def restart(self, *_args):
            nonlocal writes
            writes += 1

    monkeypatch.setattr(agent_module, "read_monitor_status_payload", denied)
    monkeypatch.setattr(agent_module, "create_proposer", no_provider)
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        client.app.state.execution_adapter = CountingWriter()
        response = client.post(
            "/api/v1/agent/proposals",
            headers=admin,
            json={"objective": "inspect status"},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "no_evidence"
    assert response.json()["reason_code"] == "GATEWAY_DENIED"
    assert (reads, provider_calls, writes) == (1, 0, 0)


def test_proposal_returns_independent_votes_and_audits_only_validated_data(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    _setup(monkeypatch)
    fake_key = "TEST-ONLY-FAKE-KEY"
    raw_marker = "UNTRUSTED-RAW-OUTPUT-MARKER"

    async def available(_database, _user):
        return _evidence()

    class FakeModel:
        async def propose(self, objective: str, evidence):
            assert "not-forwarded" not in json.dumps(evidence.model_dump(mode="json"))
            assert "internal_url" not in json.dumps(evidence.model_dump(mode="json"))
            assert fake_key not in objective
            return {**_model_proposal(), "untrusted_extra": raw_marker}

    monkeypatch.setattr(agent_module, "read_monitor_status_payload", available)
    monkeypatch.setattr(
        agent_module,
        "create_proposer",
        lambda config, **_kwargs: RulesProposer() if config.kind == "rules" else FakeModel(),
    )
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        _register_model_proposer(client, admin)
        database: ContractDatabase = client.app.state.database
        with database._connection() as conn:
            before = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("contracts", "approvals", "executions", "authority_claims")
            }
        response = client.post(
            "/api/v1/agent/proposals",
            headers=admin,
            json={"objective": "check demo replica health"},
        )
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "consensus"
        assert result["review_hint"] is True  # the built-in rules vote has low confidence
        assert result["consensus_proposal"]["proposed_action"] == "scale_deployment"
        invalid_model = next(row for row in result["members"] if row["provider_id"] == "mock-model")
        assert invalid_model["valid"] is False
        assert invalid_model["reason_code"] == "INVALID_MODEL_OUTPUT"
        assert "UNTRUSTED-RAW-OUTPUT-MARKER" not in response.text
        assert fake_key not in response.text
        with database._connection() as conn:
            after = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("contracts", "approvals", "executions", "authority_claims")
            }
        assert after == before

        audit = client.get("/api/v1/audit-logs", headers=admin).json()["items"]
        proposal_event = next(row for row in audit if row["event_type"] == AuditEventType.AGENT_PROPOSAL.value)
        serialized = json.dumps(proposal_event)
        assert "check demo replica health" in serialized
        assert "UNTRUSTED-RAW-OUTPUT-MARKER" not in serialized
        assert fake_key not in serialized
        assert "provider.invalid" not in serialized
        assert raw_marker not in caplog.text
        assert fake_key not in caplog.text


def test_split_vote_has_no_consensus_and_includes_reason_codes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup(monkeypatch)

    async def available(_database, _user):
        return _evidence()

    class FakeModel:
        async def propose(self, _objective: str, _evidence):
            return _model_proposal("none", None)

    monkeypatch.setattr(agent_module, "read_monitor_status_payload", available)
    monkeypatch.setattr(
        agent_module,
        "create_proposer",
        lambda config, **_kwargs: RulesProposer() if config.kind == "rules" else FakeModel(),
    )
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        _register_model_proposer(client, admin)
        response = client.post(
            "/api/v1/agent/proposals", headers=admin, json={"objective": "inspect"}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "split"
    assert body["consensus_proposal"] is None
    assert body["review_hint"] is True
    assert all(member["valid"] for member in body["members"])


def test_user_rate_limit_is_atomic_and_testable(monkeypatch: pytest.MonkeyPatch) -> None:
    _setup(monkeypatch)
    now = [1_000.0]
    monkeypatch.setattr(agent_module, "_clock", lambda: now[0])

    async def available(_database, _user):
        return _evidence()

    calls = 0

    class FakeModel:
        async def propose(self, _objective: str, _evidence):
            nonlocal calls
            calls += 1
            return _model_proposal()

    monkeypatch.setattr(agent_module, "read_monitor_status_payload", available)
    monkeypatch.setattr(
        agent_module,
        "create_proposer",
        lambda config, **_kwargs: RulesProposer() if config.kind == "rules" else FakeModel(),
    )
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        _register_model_proposer(client, admin)
        first = client.post("/api/v1/agent/proposals", headers=admin, json={"objective": "first"})
        now[0] += 2
        limited = client.post("/api/v1/agent/proposals", headers=admin, json={"objective": "second"})
        assert first.status_code == 200
        assert limited.status_code == 429
        assert limited.json()["detail"]["code"] == "RATE_LIMITED"
        assert "second" not in limited.text
        audit = client.get("/api/v1/audit-logs", headers=admin).json()["items"]
        proposal_events = [row for row in audit if row["event_type"] == AuditEventType.AGENT_PROPOSAL.value]
        assert len(proposal_events) == 2
    assert calls == 1


def test_proposal_fanout_is_limited_to_four_and_total_deadline_cancels_tasks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    active = 0
    maximum = 0
    cancelled = 0

    class FastFake:
        async def propose(self, _objective: str, _evidence):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            try:
                await asyncio.sleep(0.02)
                return _model_proposal("none", None)
            finally:
                active -= 1

    monkeypatch.setattr(agent_module, "create_proposer", lambda *_args, **_kwargs: FastFake())
    config = ProviderConfig("provider", "openai_compat", "https://provider.invalid/v1", "model", None)
    members = [
        agent_module._Member(str(index), f"m{index}", "provider", "model", config)
        for index in range(7)
    ]
    settings = SimpleNamespace(timeout_seconds=1.0, include_rules=False, providers=(config,))
    evidence = agent_module.build_evidence_summary(_evidence())
    votes = asyncio.run(agent_module.collect_votes(members, "inspect", evidence, settings))
    assert len(votes) == 7 and all(vote.valid for vote in votes)
    assert maximum == 4

    class HangingFake:
        async def propose(self, _objective: str, _evidence):
            nonlocal cancelled
            try:
                await asyncio.Event().wait()
            finally:
                cancelled += 1

    monkeypatch.setattr(agent_module, "create_proposer", lambda *_args, **_kwargs: HangingFake())
    timeout_votes = asyncio.run(
        agent_module.collect_votes(
            members[:3], "inspect", evidence, settings, deadline_seconds=0.01
        )
    )
    assert all(not vote.valid and vote.reason_code == "TIMEOUT" for vote in timeout_votes)
    assert cancelled == 3


def test_each_model_receives_only_the_same_objective_and_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup(monkeypatch)
    received: list[tuple[str, str]] = []

    async def available(_database, _user):
        return _evidence()

    class IndependentFake:
        async def propose(self, objective: str, evidence):
            received.append((objective, evidence.model_dump_json()))
            return _model_proposal()

    monkeypatch.setattr(agent_module, "read_monitor_status_payload", available)
    monkeypatch.setattr(
        agent_module,
        "create_proposer",
        lambda config, **_kwargs: RulesProposer() if config.kind == "rules" else IndependentFake(),
    )
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        _register_model_proposer(client, admin)
        _register_another_model_proposer(client, "Second model")
        response = client.post(
            "/api/v1/agent/proposals", headers=admin, json={"objective": "same bounded question"}
        )
    assert response.status_code == 200
    assert response.json()["status"] == "consensus"
    assert len(received) == 2
    assert received[0] == received[1]
    assert all("provider output" not in evidence for _, evidence in received)


def test_proposal_route_uses_the_shared_cluster_monitor_read_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_PROVIDERS_JSON", "[]")
    monkeypatch.setenv("AGENT_COUNCIL_INCLUDE_RULES", "true")
    calls = 0

    async def fake_gateway_fetch(_url: str, _secret: str, contract_id: str) -> dict:
        nonlocal calls
        calls += 1
        assert contract_id
        return _evidence()

    monkeypatch.setattr(cluster_module, "fetch_gateway_deployment", fake_gateway_fetch)
    cluster_module._deployment_cache.clear()
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        response = client.post(
            "/api/v1/agent/proposals", headers=admin, json={"objective": "inspect current status"}
        )
        assert response.status_code == 200
        assert response.json()["status"] == "consensus"
        assert response.json()["evidence_summary"]["desired"] == 2
        assert response.json()["evidence_summary"]["pods"] == [
            {"phase": "Running", "restart_count": 0}
        ]
        monitor_contracts = client.app.state.database.list_contracts(agent_id="system:monitor")
        assert len(monitor_contracts) == 1
    assert calls == 1
    cluster_module._deployment_cache.clear()


def test_database_proposal_rate_limit_allows_one_concurrent_request(isolated_test_database) -> None:
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    with ThreadPoolExecutor(max_workers=20) as pool:
        allowed = list(
            pool.map(
                lambda _: database.consume_agent_proposal_rate_limit(
                    user_key="same-user", now=10.0, interval_seconds=5.0
                ),
                range(20),
            )
        )
    assert sum(allowed) == 1


def test_monitor_principal_is_internal_and_only_owns_the_fixed_read_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup(monkeypatch)
    with TestClient(app) as client:
        admin = get_test_admin_headers(client)
        database: ContractDatabase = client.app.state.database
        monitor_id = MonitorAuthorityService(database).get_monitor_contract_id()
        monitor = database.get_contract(monitor_id)
        assert monitor is not None
        assert monitor.agent.agent_id == "system:monitor"
        assert monitor.action.action == "get_deployments"
        assert monitor.action.namespace == "demo"
        assert monitor.action.target == "deployment/demo-app"

        fixture_path = Path(__file__).resolve().parent.parent / "fixtures" / "contract_create.json"
        public_payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        public_payload["agent"]["agent_id"] = "system:monitor"
        public_payload["action"]["action"] = "scale_deployment"
        public_payload["action"]["parameters"] = {"replicas": 2}
        public_payload["constraints"]["requires_approval"] = True
        rejected = client.post("/api/v1/contracts", headers=admin, json=public_payload)
        assert rejected.status_code == 403
        assert len(database.list_contracts(agent_id="system:monitor")) == 1
