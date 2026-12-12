import asyncio
import json
import os
import shutil
import subprocess
import traceback
from uuid import UUID

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from app.api.v1 import cluster
from app.db.database import ContractDatabase
from app.main import app
from app.schemas.v1.contracts import ContractStatus
from app.services.authority_service import AuthorityService, GatewayClaimRequest
from app.services.monitor_authority import MonitorAuthorityService
from gateway.boundary import Authority, Gateway
from gateway.k8s_reads import KubernetesReadAdapter


def _allow_payload():
    return {
        "decision": "ALLOW",
        "reason_code": "AUTHORITY_CLAIMED",
        "namespace": "demo",
        "deployment": "demo-app",
        "desired_replicas": 2,
        "ready_replicas": 2,
        "available_replicas": 2,
        "image": "demo-app:test",
        "rollout_complete": True,
        "pods": [],
    }


def test_default_execute_url_appends_private_path_exactly_once():
    assert cluster.DEFAULT_GATEWAY_EXECUTE_URL == "http://gateway:9001"
    assert cluster.build_execute_url(cluster.DEFAULT_GATEWAY_EXECUTE_URL) == (
        "http://gateway:9001/internal/v1/execute"
    )


def test_cluster_status_requires_authentication():
    with TestClient(app) as client:
        response = client.get("/api/v1/cluster/deployment")
    assert response.status_code == 401


def test_concurrent_status_requests_coalesce_to_one_gateway_call(
    isolated_test_database, monkeypatch
):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    cluster._deployment_cache.clear()
    cluster._deployment_cache_lock = asyncio.Lock()
    calls = []

    async def fake_fetch(url, secret, contract_id):
        calls.append((url, contract_id))
        await asyncio.sleep(0.03)
        return _allow_payload()

    monkeypatch.setattr(cluster, "fetch_gateway_deployment", fake_fetch)

    async def run_concurrently():
        return await asyncio.gather(*[
            cluster.get_cluster_deployment(database) for _ in range(20)
        ])

    responses = asyncio.run(run_concurrently())
    assert len(calls) == 1
    assert all(json.loads(response.body)["decision"] == "ALLOW" for response in responses)
    assert len(database.list_contracts(agent_id="system:monitor")) == 1


def test_gateway_denial_returns_denied_not_cached_success(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    monitor_id = MonitorAuthorityService(database).get_monitor_contract_id()
    cluster._deployment_cache.clear()
    cluster._deployment_cache_lock = asyncio.Lock()
    cluster._deployment_cache[str(monitor_id)] = (
        0,
        _allow_payload(),
    )

    async def fake_fetch(_url, _secret, _contract_id):
        return cluster._denied("GATEWAY_DENIED")

    monkeypatch.setattr(cluster, "fetch_gateway_deployment", fake_fetch)
    response = asyncio.run(cluster.get_cluster_deployment(database))
    payload = json.loads(response.body)

    assert payload["decision"] == "BLOCK"
    assert payload["reason_code"] == "GATEWAY_DENIED"
    assert payload["desired_replicas"] is None


def test_status_renews_revoked_monitor_contract_before_gateway_read(
    isolated_test_database, monkeypatch
):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    monitor = MonitorAuthorityService(database)
    revoked_id = monitor.get_monitor_contract_id()
    contract = database.get_contract(revoked_id)
    with database.atomic_transaction() as conn:
        database.update_contract_status_in_tx(
            conn,
            contract_id=revoked_id,
            expected_version=contract.version,
            expected_status=ContractStatus.ACTIVE,
            new_status=ContractStatus.REVOKED,
        )
    cluster._deployment_cache.clear()
    cluster._deployment_cache_lock = asyncio.Lock()
    fetched_ids = []

    async def fake_fetch(_url, _secret, contract_id):
        fetched_ids.append(contract_id)
        return _allow_payload()

    monkeypatch.setattr(cluster, "fetch_gateway_deployment", fake_fetch)
    response = asyncio.run(cluster.get_cluster_deployment(database))

    assert json.loads(response.body)["decision"] == "ALLOW"
    assert fetched_ids and fetched_ids[0] != str(revoked_id)
    assert len(database.list_contracts(agent_id="system:monitor")) == 2


@pytest.mark.skipif(
    not os.environ.get("GATEWAY_KUBECONFIG") or shutil.which("kubectl") is None,
    reason="requires GATEWAY_KUBECONFIG, kubectl, and the live demo/demo-app cluster",
)
def test_live_status_panel_data_matches_kubectl(isolated_test_database, monkeypatch):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    monitor_id = MonitorAuthorityService(database).get_monitor_contract_id()
    authority_service = AuthorityService(database)
    authority = _MonitorProvider(authority_service, monitor_id)
    gateway = Gateway(
        authority=authority,
        adapter=KubernetesReadAdapter.from_env(),
        action_id_factory=lambda: "live-monitor-status-read",
    )

    async def execute_live_read(_url, _secret, _contract_id):
        try:
            result = gateway.execute(
                None,
                "get_deployment",
                {"namespace": "demo", "name": "demo-app"},
            )
        except Exception:
            raise AssertionError(
                f"live monitor read was denied: {authority.last_refusal}; {authority.last_error}"
            ) from None
        return result.model_dump(mode="json")

    monkeypatch.setattr(cluster, "fetch_gateway_deployment", execute_live_read)
    response = asyncio.run(cluster.get_cluster_deployment(database))
    panel = json.loads(response.body)
    kubectl = subprocess.run(
        ["kubectl", "-n", "demo", "get", "deployment", "demo-app", "-o", "json"],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "KUBECONFIG": os.environ["GATEWAY_KUBECONFIG"]},
    )
    deployment = json.loads(kubectl.stdout)
    status = deployment.get("status") or {}
    assert panel["decision"] == "ALLOW"
    assert panel["desired_replicas"] == (deployment.get("spec") or {}).get("replicas")
    assert panel["ready_replicas"] == status.get("readyReplicas")
    assert panel["available_replicas"] == status.get("availableReplicas")


class _MonitorProvider:
    def __init__(self, service: AuthorityService, contract_id: UUID) -> None:
        self.service = service
        self.contract_id = contract_id
        self.last_refusal = None
        self.last_error = None

    def current(self):
        try:
            return Authority.model_validate_json(
                json.dumps(jsonable_encoder(self.service.current(self.contract_id)))
            ).model_dump()
        except Exception as error:
            frame = traceback.extract_tb(error.__traceback__)[-1]
            self.last_error = f"{type(error).__name__} at {frame.name}:{frame.lineno}"
            raise

    def claim(self, action):
        try:
            request = GatewayClaimRequest.model_validate(action.model_dump(mode="json"))
            self.last_refusal = self.service.claim(self.contract_id, request)
            return self.last_refusal is None
        except Exception as error:
            frame = traceback.extract_tb(error.__traceback__)[-1]
            self.last_error = f"{type(error).__name__} at {frame.name}:{frame.lineno}"
            raise
