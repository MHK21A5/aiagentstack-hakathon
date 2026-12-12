from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.authority import create_authority_router
from app.db.database import ContractDatabase
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import AgentIdentity
from app.schemas.v1.contracts import ContractConstraints, ContractCreate
from app.services.contract_service import ContractService
from gateway.authority_http import HttpAuthorityProvider
from gateway.boundary import DeploymentSnapshot, GetDeploymentRequest, LogsSnapshot, PodSummary, ReadLogsRequest
from gateway.mcp_server import create_mcp_server
from gateway.k8s_reads import KubernetesReadAdapter

SECRET = "e2e-gateway-secret"


class CountingAdapter:
    def __init__(self) -> None:
        self.calls = 0

    def get_deployment(self, request: GetDeploymentRequest) -> DeploymentSnapshot:
        self.calls += 1
        return DeploymentSnapshot(
            desired_replicas=1,
            ready_replicas=1,
            available_replicas=1,
            image="demo-app:test",
            rollout_complete=True,
            pods=[PodSummary(name="demo-app-0", phase="Running", restarts=0)],
        )

    def read_logs(self, request: ReadLogsRequest) -> LogsSnapshot:
        self.calls += 1
        return LogsSnapshot(
            pod_name="demo-app-0",
            log_lines_untrusted_data=['token="synthetic-e2e-secret"'],
            truncated=False,
        )


def _contract(database: ContractDatabase, *, action="get_deployments", approval=False):
    return ContractService(database).create_contract(
        ContractCreate(
            agent=AgentIdentity(agent_id="e2e-agent", agent_name="E2E Agent"),
            requested_by="e2e-test",
            action=ActionRequest(
                action=action,
                target="deployment/demo-app",
                namespace="demo",
                parameters={},
            ),
            constraints=ContractConstraints(
                requires_approval=approval,
                max_executions=1,
                expires_in_seconds=900,
            ),
        )
    )


def _setup_database(database_path) -> ContractDatabase:
    database = ContractDatabase(database_path)
    database.init_db()
    return database


def _client(database: ContractDatabase, monkeypatch):
    monkeypatch.setenv("GATEWAY_SHARED_SECRET", SECRET)
    application = FastAPI()
    application.state.database = database
    application.include_router(create_authority_router())
    return TestClient(application)


def _server_with_backend(client: TestClient, contract_id: str, adapter: CountingAdapter, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "request",
        lambda method, url, **kwargs: client.request(
            method,
            url,
            headers=kwargs.get("headers"),
            json=kwargs.get("json"),
        ),
    )
    provider = HttpAuthorityProvider("http://testserver", SECRET, contract_id)
    return create_mcp_server(
        adapter,
        authority_provider=provider,
        action_id_factory=lambda: f"e2e-{uuid4()}",
    )


def _parse_tool_result(raw_result) -> dict:
    blocks = raw_result[0] if isinstance(raw_result, tuple) else raw_result
    return json.loads(blocks[0].text)


def _count(database: ContractDatabase, table: str) -> int:
    assert table in {"authority_claims", "executions"}
    with database._connection() as conn:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_real_contract_mcp_read_claims_once_then_dispatches_and_redacts(
    isolated_test_database, monkeypatch
):
    database = _setup_database(isolated_test_database)
    contract = _contract(database)
    adapter = CountingAdapter()
    with _client(database, monkeypatch) as backend_client:
        server = _server_with_backend(backend_client, str(contract.contract_id), adapter, monkeypatch)
        result = asyncio.run(
            server.call_tool("get_deployment", {"namespace": "demo", "name": "demo-app"})
        )
        payload = _parse_tool_result(result)
        assert payload["decision"] == "ALLOW"
        assert payload["deployment"] == "demo-app"
        assert adapter.calls == 1
        assert _count(database, "authority_claims") == 1
        assert _count(database, "executions") == 0

        logs = asyncio.run(
            server.call_tool(
                "read_logs",
                {"namespace": "demo", "deployment": "demo-app", "tail_lines": 100},
            )
        )
        # This contract delegates only the deployment read; the log read is refused.
        logs_payload = _parse_tool_result(logs)
        assert logs_payload["decision"] == "BLOCK"
        assert adapter.calls == 1
        assert _count(database, "authority_claims") == 1


def test_log_contract_dispatch_redacts_untrusted_logs(isolated_test_database, monkeypatch):
    database = _setup_database(isolated_test_database)
    contract = _contract(database, action="get_pod_logs")
    adapter = CountingAdapter()
    with _client(database, monkeypatch) as backend_client:
        server = _server_with_backend(backend_client, str(contract.contract_id), adapter, monkeypatch)
        raw = asyncio.run(
            server.call_tool(
                "read_logs",
                {"namespace": "demo", "deployment": "demo-app", "tail_lines": 100},
            )
        )
    payload = _parse_tool_result(raw)
    assert payload["decision"] == "ALLOW"
    assert adapter.calls == 1
    assert "synthetic-e2e-secret" not in str(payload)
    assert "[REDACTED]" in str(payload)


def test_revoked_then_expired_contracts_block_without_dispatch(
    isolated_test_database, monkeypatch
):
    database = _setup_database(isolated_test_database)
    adapter = CountingAdapter()
    with _client(database, monkeypatch) as backend_client:
        revoked = _contract(database)
        with database.atomic_transaction() as conn:
            conn.execute("UPDATE contracts SET status='REVOKED' WHERE contract_id=?", (str(revoked.contract_id),))
        server = _server_with_backend(backend_client, str(revoked.contract_id), adapter, monkeypatch)
        revoked_result = asyncio.run(
            server.call_tool("get_deployment", {"namespace": "demo", "name": "demo-app"})
        )
        assert _parse_tool_result(revoked_result)["decision"] == "BLOCK"
        assert adapter.calls == 0
        assert _count(database, "authority_claims") == 0

        expired = _contract(database)
        past = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
        earlier = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
        with database.atomic_transaction() as conn:
            conn.execute(
                "UPDATE contracts SET created_at=?, expires_at=? WHERE contract_id=?",
                (earlier, past, str(expired.contract_id)),
            )
        server = _server_with_backend(backend_client, str(expired.contract_id), adapter, monkeypatch)
        expired_result = asyncio.run(
            server.call_tool("get_deployment", {"namespace": "demo", "name": "demo-app"})
        )
    assert _parse_tool_result(expired_result)["decision"] == "BLOCK"
    assert adapter.calls == 0
    assert _count(database, "authority_claims") == 0


def test_unapproved_review_and_wrong_tool_never_dispatch(
    isolated_test_database, monkeypatch
):
    database = _setup_database(isolated_test_database)
    review = _contract(database, action="get_pod_logs", approval=True)
    adapter = CountingAdapter()
    with _client(database, monkeypatch) as backend_client:
        review_server = _server_with_backend(backend_client, str(review.contract_id), adapter, monkeypatch)
        review_result = asyncio.run(
            review_server.call_tool(
                "read_logs",
                {"namespace": "demo", "deployment": "demo-app", "tail_lines": 100},
            )
        )
        assert _parse_tool_result(review_result)["decision"] == "BLOCK"
        assert adapter.calls == 0

        allow = _contract(database)
        wrong_tool_server = _server_with_backend(backend_client, str(allow.contract_id), adapter, monkeypatch)
        wrong_tool_result = asyncio.run(
            wrong_tool_server.call_tool(
                "read_logs",
                {"namespace": "demo", "deployment": "demo-app", "tail_lines": 100},
            )
        )
    assert _parse_tool_result(wrong_tool_result)["decision"] == "BLOCK"
    assert adapter.calls == 0
    assert _count(database, "authority_claims") == 0


@pytest.mark.skipif(
    not os.environ.get("GATEWAY_KUBECONFIG"),
    reason="requires GATEWAY_KUBECONFIG for the live demo/demo-app cluster",
)
def test_live_backend_authority_read_targets_demo_demo_app(isolated_test_database, monkeypatch):
    database = _setup_database(isolated_test_database)
    contract = _contract(database)
    adapter = KubernetesReadAdapter.from_env()
    with _client(database, monkeypatch) as backend_client:
        server = _server_with_backend(
            backend_client,
            str(contract.contract_id),
            adapter,
            monkeypatch,
        )
        raw = asyncio.run(
            server.call_tool("get_deployment", {"namespace": "demo", "name": "demo-app"})
        )
    payload = _parse_tool_result(raw)
    assert payload["decision"] == "ALLOW"
    assert payload["namespace"] == "demo"
    assert payload["deployment"] == "demo-app"
    assert _count(database, "authority_claims") == 1
