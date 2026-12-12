"""Step 11 — Real Kubernetes Workload Validation & Execution Lifecycle Hardening Tests."""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from kubernetes.client.rest import ApiException

from app.db.database import ContractDatabase
from app.execution.base import ExecutionAdapterResult, ExecutionTimeoutError
from app.execution.kubernetes_adapter import (
    KubernetesSandboxAdapter,
    generated_job_name,
)
from app.execution.sandbox import LocalMockSandboxAdapter
from app.main import app
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import AgentIdentity, PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorCode, ErrorDetail
from app.schemas.v1.executions import ExecutionResponse, ExecutionStatus
from app.services.execution_service import ExecutionService
from tests.conftest import get_test_admin_headers


def _reset_cached_adapter() -> None:
    if hasattr(app.state, "execution_adapter"):
        delattr(app.state, "execution_adapter")


@pytest.fixture(autouse=True)
def _clear_execution_adapter_state():
    _reset_cached_adapter()
    yield
    _reset_cached_adapter()


def _register_and_login_agent(client: TestClient, username: str) -> tuple[dict[str, str], dict]:
    password = "AgentPassword123!"
    reg = client.post("/api/v1/auth/register", json={"username": username, "password": password})
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    data = login.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]


def _create_agentshield_read_contract(
    client: TestClient,
    headers: dict[str, str],
    *,
    action: str = "list_pods",
    target: str = "pods",
    max_executions: int = 1,
) -> dict:
    payload = {
        "agent": {"agent_id": "ignored-client-id", "agent_name": "Step11 Agent"},
        "requested_by": "ignored-requester",
        "action": {
            "action": action,
            "target": target,
            "namespace": "agentshield",
            "parameters": {},
        },
        "constraints": {
            "requires_approval": False,
            "max_executions": max_executions,
            "expires_in_seconds": 600,
        },
    }
    resp = client.post("/api/v1/contracts", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_execution_lifecycle_transitions_pending_running_terminal_and_audit_events(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify exact PENDING -> RUNNING -> SUCCEEDED/FAILED/UNKNOWN state transitions and audits."""
    observed_transitions: list[tuple[str, str]] = []
    db = ContractDatabase(db_path=isolated_test_database)

    orig_insert = ContractDatabase.insert_execution_in_tx
    orig_transition = ContractDatabase.transition_execution_status_in_tx
    orig_update = ContractDatabase.update_execution_outcome_in_tx

    def _spy_insert(self, conn, *, execution, **kwargs):
        observed_transitions.append((str(execution.execution_id), f"INSERT:{execution.status.value}"))
        return orig_insert(self, conn, execution=execution, **kwargs)

    def _spy_transition(self, conn, *, execution_id, expected_status, new_status, updated_at):
        observed_transitions.append((str(execution_id), f"{expected_status.value}->{new_status.value}"))
        return orig_transition(
            self,
            conn,
            execution_id=execution_id,
            expected_status=expected_status,
            new_status=new_status,
            updated_at=updated_at,
        )

    def _spy_update(self, conn, *, execution, updated_at, **kwargs):
        observed_transitions.append((str(execution.execution_id), f"FINAL:{execution.status.value}"))
        return orig_update(self, conn, execution=execution, updated_at=updated_at, **kwargs)

    monkeypatch.setattr(ContractDatabase, "insert_execution_in_tx", _spy_insert)
    monkeypatch.setattr(ContractDatabase, "transition_execution_status_in_tx", _spy_transition)
    monkeypatch.setattr(ContractDatabase, "update_execution_outcome_in_tx", _spy_update)

    with TestClient(app) as client:
        agent_headers, _ = _register_and_login_agent(client, "lifecycle-spy-agent")
        admin_headers = get_test_admin_headers(client)

        # 1. PENDING -> RUNNING -> SUCCEEDED
        c_ok = _create_agentshield_read_contract(client, agent_headers)
        app.state.execution_adapter = LocalMockSandboxAdapter(available=True)
        res_ok = client.post("/api/v1/executions", json={"contract_id": c_ok["contract_id"]}, headers=agent_headers).json()
        assert res_ok["status"] == "SUCCEEDED"

        # 2. PENDING -> RUNNING -> FAILED
        c_fail = _create_agentshield_read_contract(client, agent_headers)
        app.state.execution_adapter = LocalMockSandboxAdapter(available=False)
        res_fail = client.post("/api/v1/executions", json={"contract_id": c_fail["contract_id"]}, headers=agent_headers).json()
        assert res_fail["status"] == "FAILED"

        # 3. PENDING -> RUNNING -> UNKNOWN
        c_unk = _create_agentshield_read_contract(client, agent_headers)

        class _TimeoutAdapter:
            def execute(self, contract, *, execution_id, timeout_seconds=30.0):
                raise ExecutionTimeoutError("Simulated Kubernetes rollout timeout.")

        app.state.execution_adapter = _TimeoutAdapter()
        res_unk = client.post("/api/v1/executions", json={"contract_id": c_unk["contract_id"]}, headers=agent_headers).json()
        assert res_unk["status"] == "UNKNOWN"

        for eid, expected_final in (
            (res_ok["execution_id"], "FINAL:SUCCEEDED"),
            (res_fail["execution_id"], "FINAL:FAILED"),
            (res_unk["execution_id"], "FINAL:UNKNOWN"),
        ):
            seq = [stage for item_id, stage in observed_transitions if item_id == eid]
            assert seq == ["INSERT:PENDING", "PENDING->RUNNING", expected_final]

        # Check matching audit trail order for SUCCEEDED contract
        events = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": c_ok["contract_id"]},
            headers=admin_headers,
        ).json()["items"]
        event_seq = [e["event_type"] for e in reversed(events)]
        assert event_seq == [
            "CONTRACT_CREATED",
            "EXECUTION_REQUESTED",
            "EXECUTION_STARTED",
            "EXECUTION_SUCCEEDED",
        ]


def test_concurrent_executions_enforce_max_executions_atomically(
    isolated_test_database: Path,
) -> None:
    """Concurrent POST /api/v1/executions calls cannot bypass max_executions."""
    class _SlowAdapter:
        def __init__(self) -> None:
            self.calls = 0
            self.lock = threading.Lock()

        def execute(self, contract, *, execution_id, timeout_seconds=30.0):
            with self.lock:
                self.calls += 1
            time.sleep(0.05)
            return ExecutionAdapterResult(
                status=ExecutionStatus.SUCCEEDED,
                result={
                    "execution_id": str(execution_id),
                    "sandbox_mode": "kubernetes",
                    "simulated": False,
                    "pods": [],
                    "count": 0,
                },
            )

    slow_adapter = _SlowAdapter()
    with TestClient(app) as client:
        app.state.execution_adapter = slow_adapter
        agent_headers, user = _register_and_login_agent(client, "concurrent-agent")
        admin_headers = get_test_admin_headers(client)

        c1 = _create_agentshield_read_contract(client, agent_headers, max_executions=1)
        actor = UserResponse.model_validate(user)
        db = ContractDatabase(db_path=isolated_test_database)

        def _invoke(_idx: int) -> ExecutionResponse:
            svc = ExecutionService(database=db, adapter=slow_adapter)
            return svc.execute_contract(contract_id=UUID(c1["contract_id"]), actor=actor)

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_invoke, range(6)))

        succeeded = [r for r in results if r.status == ExecutionStatus.SUCCEEDED]
        blocked = [r for r in results if r.status == ExecutionStatus.BLOCKED]
        assert len(succeeded) == 1
        assert len(blocked) == 5
        assert all(
            r.error is not None and r.error.code == ErrorCode.EXECUTION_LIMIT_EXCEEDED
            for r in blocked
        )
        assert slow_adapter.calls == 1

        # Verify max_executions=2 with 5 concurrent calls
        slow_adapter.calls = 0
        c2 = _create_agentshield_read_contract(client, agent_headers, max_executions=2)

        def _invoke2(_idx: int) -> ExecutionResponse:
            svc = ExecutionService(database=db, adapter=slow_adapter)
            return svc.execute_contract(contract_id=UUID(c2["contract_id"]), actor=actor)

        with ThreadPoolExecutor(max_workers=5) as pool:
            results2 = list(pool.map(_invoke2, range(5)))

        assert sum(1 for r in results2 if r.status == ExecutionStatus.SUCCEEDED) == 2
        assert sum(1 for r in results2 if r.status == ExecutionStatus.BLOCKED) == 3
        assert slow_adapter.calls == 2

        audits = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": c1["contract_id"], "limit": 50},
            headers=admin_headers,
        ).json()["items"]
        assert sum(1 for a in audits if a["event_type"] == "EXECUTION_SUCCEEDED") == 1
        assert sum(1 for a in audits if a["event_type"] == "EXECUTION_BLOCKED") == 5


def test_reconciliation_handles_pending_and_unknown_without_relaunching(
    isolated_test_database: Path,
) -> None:
    """Interrupted PENDING and timed-out UNKNOWN executions reconcile safely via read-only inspection."""
    with TestClient(app) as client:
        agent_headers, _ = _register_and_login_agent(client, "reconcile-agent")
        admin_headers = get_test_admin_headers(client)
        c1 = _create_agentshield_read_contract(client, agent_headers)

    db = ContractDatabase(db_path=isolated_test_database)
    pending_id = uuid4()
    unknown_id = uuid4()
    now = datetime.now(timezone.utc)
    contract = db.get_contract(UUID(c1["contract_id"]))
    assert contract is not None

    with db.atomic_transaction() as conn:
        db.insert_execution_in_tx(
            conn,
            execution=ExecutionResponse(execution_id=pending_id, contract_id=contract.contract_id, status=ExecutionStatus.PENDING),
            contract_version=contract.version,
            digest=contract.digest,
            agent_id=contract.agent.agent_id,
            action_name=contract.action.action,
            created_at=now,
        )
        db.insert_execution_in_tx(
            conn,
            execution=ExecutionResponse(
                execution_id=unknown_id,
                contract_id=contract.contract_id,
                status=ExecutionStatus.UNKNOWN,
                error=ErrorDetail(code=ErrorCode.EXECUTION_FAILED, message="Timed out awaiting job"),
            ),
            contract_version=contract.version,
            digest=contract.digest,
            agent_id=contract.agent.agent_id,
            action_name=contract.action.action,
            created_at=now,
        )

    core_api = MagicMock()
    apps_api = MagicMock()
    batch_api = MagicMock()

    def _read_job_status(*, name: str, namespace: str, _request_timeout: int = 5):
        if name == generated_job_name(unknown_id):
            # Completed via Complete condition even if succeeded count isn't populated yet
            return SimpleNamespace(
                status=SimpleNamespace(
                    succeeded=0,
                    failed=0,
                    active=0,
                    conditions=[SimpleNamespace(type="Complete", status="True")],
                )
            )
        raise ApiException(status=404, reason="Not Found")

    batch_api.read_namespaced_job_status.side_effect = _read_job_status
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="agentshield",
    )

    service = ExecutionService(database=db, adapter=adapter)
    reconciled = service.reconcile_running_executions(include_unknown=True)
    by_id = {r.execution_id: r for r in reconciled}

    assert by_id[pending_id].status == ExecutionStatus.UNKNOWN
    assert by_id[unknown_id].status == ExecutionStatus.SUCCEEDED
    assert by_id[unknown_id].result is not None and by_id[unknown_id].result["reconciled"] is True

    # Cleanup called once for confirmed completed unknown_id job, zero relaunches
    batch_api.delete_namespaced_job.assert_called_once_with(
        name=generated_job_name(unknown_id),
        namespace="agentshield",
        propagation_policy="Background",
        _request_timeout=5,
    )
    batch_api.create_namespaced_job.assert_not_called()
    core_api.list_namespaced_pod.assert_not_called()

    # Check audit trail recorded reconciliation cleanly
    with TestClient(app) as client:
        logs = client.get(
            "/api/v1/audit-logs",
            params={"contract_id": str(contract.contract_id)},
            headers=admin_headers,
        ).json()["items"]
        assert any(
            e["event_type"] == AuditEventType.EXECUTION_SUCCEEDED.value
            and (e.get("metadata") or {}).get("reconciled_from") == "UNKNOWN"
            for e in logs
        )


def test_startup_lifespan_reconciles_interrupted_executions_safely(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FastAPI lifespan reconciles leftover PENDING/RUNNING rows safely even if executor fails."""
    with TestClient(app) as client:
        agent_headers, _ = _register_and_login_agent(client, "startup-reconcile-agent")
        c1 = _create_agentshield_read_contract(client, agent_headers)

    db = ContractDatabase(db_path=isolated_test_database)
    contract = db.get_contract(UUID(c1["contract_id"]))
    assert contract is not None
    interrupted_id = uuid4()
    with db.atomic_transaction() as conn:
        db.insert_execution_in_tx(
            conn,
            execution=ExecutionResponse(
                execution_id=interrupted_id,
                contract_id=contract.contract_id,
                status=ExecutionStatus.RUNNING,
            ),
            contract_version=contract.version,
            digest=contract.digest,
            agent_id=contract.agent.agent_id,
            action_name=contract.action.action,
            created_at=datetime.now(timezone.utc),
        )

    # Even if Kubernetes is selected and unreachable at startup, startup must not crash
    # and must mark interrupted executions as UNKNOWN rather than relaunching.
    monkeypatch.setenv("AGENTSHIELD_EXECUTOR", "kubernetes")
    monkeypatch.setenv("AGENTSHIELD_KUBECONFIG", "C:/nonexistent/kubeconfig.yaml")

    with TestClient(app) as client:
        admin_headers = get_test_admin_headers(client)
        rec_exec = client.get(f"/api/v1/executions/{interrupted_id}", headers=admin_headers).json()
        assert rec_exec["status"] == ExecutionStatus.UNKNOWN.value


def test_k8s_adapter_hardened_read_fields_job_preservation_and_rollout_uncertainty() -> None:
    """Verify enriched pod fields, target namespace check, job preservation on 503, and rollout scale check."""
    core_api = MagicMock()
    apps_api = MagicMock()
    batch_api = MagicMock()

    core_api.list_namespaced_pod.return_value = SimpleNamespace(
        items=[
            SimpleNamespace(
                metadata=SimpleNamespace(name="agentshield-demo-abc", namespace="agentshield"),
                status=SimpleNamespace(phase="Running", pod_ip="10.244.0.6"),
            ),
            SimpleNamespace(
                metadata=SimpleNamespace(name="starting-pod", namespace="agentshield"),
                status=SimpleNamespace(phase="Pending", pod_ip=None),
            ),
        ]
    )
    core_api.read_namespaced_pod.return_value = SimpleNamespace(
        metadata=SimpleNamespace(name="agentshield-demo-abc", namespace="agentshield"),
        status=SimpleNamespace(phase="Running", pod_ip="10.244.0.6"),
    )

    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
        allowed_namespaces={"demo", "agentshield"},
        poll_interval_seconds=0.01,
        sleep=lambda _s: None,
    )

    now = datetime.now(timezone.utc)
    list_contract = ContractResponse(
        contract_id=uuid4(),
        version=1,
        status=ContractStatus.ACTIVE,
        agent=AgentIdentity(agent_id="agent-1", agent_name="Agent 1"),
        action=ActionRequest(action="list_pods", target="pods", namespace="agentshield", parameters={}),
        constraints=ContractConstraints(requires_approval=False, max_executions=1, expires_in_seconds=600),
        policy_decision=PolicyDecision.ALLOW,
        digest="sha256:" + ("b" * 64),
        created_at=now,
        expires_at=datetime.fromtimestamp(now.timestamp() + 600, tz=timezone.utc),
    )

    list_res = adapter.execute(list_contract, execution_id=uuid4())
    assert list_res.status == ExecutionStatus.SUCCEEDED
    assert list_res.result is not None
    assert list_res.result["pods"] == [
        {
            "name": "agentshield-demo-abc",
            "namespace": "agentshield",
            "status": "Running",
            "phase": "Running",
            "ip": "10.244.0.6",
        },
        {
            "name": "starting-pod",
            "namespace": "agentshield",
            "status": "Pending",
            "phase": "Pending",
            "ip": None,
        },
    ]
    # Connectivity probe used target contract namespace ("agentshield"), not "demo"
    assert core_api.list_namespaced_pod.call_args_list[0].kwargs["namespace"] == "agentshield"

    describe_contract = list_contract.model_copy(
        update={
            "action": ActionRequest(
                action="describe_pod",
                target="pod/agentshield-demo-abc",
                namespace="agentshield",
                parameters={},
            )
        }
    )
    desc_res = adapter.execute(describe_contract, execution_id=uuid4())
    assert desc_res.status == ExecutionStatus.SUCCEEDED
    assert desc_res.result is not None
    assert desc_res.result["pod"] == "agentshield-demo-abc"
    assert desc_res.result["namespace"] == "agentshield"
    assert desc_res.result["status"] == "Running"
    assert desc_res.result["ip"] == "10.244.0.6"

    # Transient 503 while polling active sandbox job preserves the Job (no delete) and raises ExecutionTimeoutError
    batch_api.read_namespaced_job_status.side_effect = ApiException(status=503, reason="Service Unavailable")
    with pytest.raises(ExecutionTimeoutError):
        adapter.execute_sandbox_job(contract=list_contract, execution_id=uuid4(), timeout_seconds=1.0)
    batch_api.delete_namespaced_job.assert_not_called()

    # Post-mutation 503 during deployment rollout polling raises ExecutionTimeoutError (UNKNOWN), NOT FAILED
    scale_contract = ContractResponse(
        contract_id=uuid4(),
        version=1,
        status=ContractStatus.ACTIVE,
        agent=AgentIdentity(agent_id="agent-1", agent_name="Agent 1"),
        action=ActionRequest(
            action="scale_deployment",
            target="deployment/demo-app",
            namespace="demo",
            parameters={"replicas": 3},
        ),
        constraints=ContractConstraints(requires_approval=False, max_executions=1, expires_in_seconds=600),
        policy_decision=PolicyDecision.ALLOW,
        digest="sha256:" + ("c" * 64),
        created_at=now,
        expires_at=datetime.fromtimestamp(now.timestamp() + 600, tz=timezone.utc),
    )
    apps_api.read_namespaced_deployment.side_effect = ApiException(status=503, reason="Service Unavailable")
    with pytest.raises(ExecutionTimeoutError):
        adapter.execute(scale_contract, execution_id=uuid4())

    # Reconciliation must NOT mark scale_deployment(3) as SUCCEEDED when spec.replicas is still 1
    apps_api.read_namespaced_deployment.side_effect = None
    apps_api.read_namespaced_deployment.return_value = SimpleNamespace(
        metadata=SimpleNamespace(generation=1),
        spec=SimpleNamespace(replicas=1),
        status=SimpleNamespace(observed_generation=1, updated_replicas=1, ready_replicas=1, available_replicas=1),
    )
    batch_api.read_namespaced_job_status.side_effect = ApiException(status=404, reason="Not Found")
    reconcile_outcome = adapter.inspect_workload(execution_id=uuid4(), contract=scale_contract)
    assert reconcile_outcome is not None
    assert reconcile_outcome.status == ExecutionStatus.UNKNOWN


@pytest.mark.skipif(
    os.environ.get("AGENTSHIELD_RUN_LIVE_K8S_TESTS", "").lower() != "true",
    reason="Set AGENTSHIELD_RUN_LIVE_K8S_TESTS=true to run live Kubernetes workload validation",
)
def test_live_k8s_workload_reads_and_disposable_job_lifecycle(
    isolated_test_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validate real pod reads on agentshield-demo and full disposable Job lifecycle on live K8s."""
    from kubernetes import client as k8s_client

    monkeypatch.setenv("AGENTSHIELD_EXECUTOR", "kubernetes")
    monkeypatch.setenv("AGENTSHIELD_K8S_NAMESPACE", "agentshield")
    monkeypatch.delenv("GATEWAY_KUBECONFIG", raising=False)

    with TestClient(app) as client:
        _reset_cached_adapter()
        agent_headers, _ = _register_and_login_agent(client, "step11-live-agent")

        # 1. Read real pods in agentshield namespace via full API + ExecutionService
        list_contract = _create_agentshield_read_contract(
            client, agent_headers, action="list_pods", target="pods"
        )
        list_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": list_contract["contract_id"]},
            headers=agent_headers,
        )
        assert list_exec.status_code == 201, list_exec.text
        list_body = list_exec.json()
        assert list_body["status"] == "SUCCEEDED", list_body
        result = list_body["result"]
        assert result["sandbox_mode"] == "kubernetes"
        assert result["simulated"] is False
        assert result["namespace"] == "agentshield"
        assert result["count"] >= 1

        demo_pods = [p for p in result["pods"] if str(p.get("name", "")).startswith("agentshield-demo")]
        assert demo_pods, f"Expected running agentshield-demo pod in {result['pods']}"
        live_pod = demo_pods[0]
        assert live_pod["namespace"] == "agentshield"
        assert live_pod["status"] == "Running"
        assert live_pod["ip"]

        # 2. Describe that exact live Pod through another contract execution
        desc_contract = _create_agentshield_read_contract(
            client, agent_headers, action="describe_pod", target=f"pod/{live_pod['name']}"
        )
        desc_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": desc_contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert desc_exec["status"] == "SUCCEEDED"
        assert desc_exec["result"]["pod"] == live_pod["name"]
        assert desc_exec["result"]["namespace"] == "agentshield"
        assert desc_exec["result"]["status"] == "Running"
        assert desc_exec["result"]["ip"] == live_pod["ip"]

        # 3. Verify agentshield-demo deployment metadata via get_deployments (read-only)
        dep_contract = _create_agentshield_read_contract(
            client, agent_headers, action="get_deployments", target="deployments"
        )
        dep_exec = client.post(
            "/api/v1/executions",
            json={"contract_id": dep_contract["contract_id"]},
            headers=agent_headers,
        ).json()
        assert dep_exec["status"] == "SUCCEEDED"
        assert any(
            d["name"] == "agentshield-demo" and d["replicas"] == 1
            for d in dep_exec["result"]["deployments"]
        )

    # 4. Validate real disposable restricted Kubernetes Job lifecycle (success + cleanup, then timeout preservation + reconciliation)
    adapter = KubernetesSandboxAdapter.from_env(verify=True)
    batch_api = k8s_client.BatchV1Api()
    job_contract = ContractResponse(
        contract_id=uuid4(),
        version=1,
        status=ContractStatus.ACTIVE,
        agent=AgentIdentity(agent_id="step11-job-agent", agent_name="Step11 Job Agent"),
        action=ActionRequest(action="list_pods", target="pods", namespace="agentshield", parameters={}),
        constraints=ContractConstraints(requires_approval=False, max_executions=1, expires_in_seconds=600),
        policy_decision=PolicyDecision.ALLOW,
        digest="sha256:" + ("d" * 64),
        created_at=datetime.now(timezone.utc),
        expires_at=datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() + 600, tz=timezone.utc),
    )

    ok_exec_id = uuid4()
    ok_job_name = generated_job_name(ok_exec_id)
    try:
        ok_res = adapter.execute_sandbox_job(
            contract=job_contract,
            execution_id=ok_exec_id,
            timeout_seconds=60.0,
        )
        assert ok_res.status == ExecutionStatus.SUCCEEDED
        assert ok_res.result is not None
        assert ok_res.result["workload_name"] == ok_job_name
        assert ok_res.result["simulated"] is False

        # Verify explicit post-completion cleanup (404 or deletionTimestamp)
        try:
            remaining = batch_api.read_namespaced_job_status(name=ok_job_name, namespace="agentshield")
            assert remaining.metadata.deletion_timestamp is not None
        except ApiException as exc:
            assert exc.status == 404
    finally:
        adapter._cleanup_job(job_name=ok_job_name, namespace="agentshield")

    # Timeout -> workload MUST remain preserved (not deleted), then reconcile via inspect_workload()
    timeout_exec_id = uuid4()
    timeout_job_name = generated_job_name(timeout_exec_id)
    ticks = iter([0.0, 100.0])
    adapter._monotonic = lambda: next(ticks, 100.0)
    try:
        with pytest.raises(ExecutionTimeoutError):
            adapter.execute_sandbox_job(
                contract=job_contract,
                execution_id=timeout_exec_id,
                timeout_seconds=20.0,
            )
        adapter._monotonic = time.monotonic

        preserved = batch_api.read_namespaced_job_status(name=timeout_job_name, namespace="agentshield")
        assert preserved.metadata.name == timeout_job_name
        assert preserved.metadata.deletion_timestamp is None

        # Reconcile read-only until completed & cleaned up (no relaunch!)
        deadline = time.monotonic() + 60.0
        reconciled_outcome = None
        while time.monotonic() < deadline:
            reconciled_outcome = adapter.inspect_workload(
                execution_id=timeout_exec_id,
                contract=job_contract,
            )
            if reconciled_outcome is not None and reconciled_outcome.status in {
                ExecutionStatus.SUCCEEDED,
                ExecutionStatus.FAILED,
            }:
                break
            time.sleep(0.5)

        assert reconciled_outcome is not None
        assert reconciled_outcome.status == ExecutionStatus.SUCCEEDED
        assert reconciled_outcome.result is not None
        assert reconciled_outcome.result["reconciled"] is True
        assert reconciled_outcome.result["workload_name"] == timeout_job_name
    finally:
        adapter._monotonic = time.monotonic
        adapter._cleanup_job(job_name=timeout_job_name, namespace="agentshield")
