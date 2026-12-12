"""Tests for Step 9 & 9.1 KubernetesSandboxAdapter, lifecycle, cleanup, and recovery."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from kubernetes.client.rest import ApiException
from urllib3.exceptions import MaxRetryError

from app.db.database import ContractDatabase
from app.execution.base import ExecutionTimeoutError, SandboxUnavailableError
from app.execution.factory import create_execution_adapter
from app.execution.kubernetes_adapter import (
    DEFAULT_SANDBOX_IMAGE,
    KubernetesSandboxAdapter,
    generated_job_name,
)
from app.execution.sandbox import LocalMockSandboxAdapter
from app.main import app
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.audit import AuditEventType, AuditLogListResponse
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import AgentIdentity, PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorCode
from app.schemas.v1.executions import ExecutionResponse, ExecutionStatus
from app.services.execution_service import ExecutionService
from tests.conftest import get_test_admin_headers

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _sample_contract(
    *,
    action: str = "scale_deployment",
    namespace: str = "demo",
    target: str = "deployment/demo-app",
    parameters: dict | None = None,
) -> ContractResponse:
    now = datetime.now(timezone.utc)
    return ContractResponse(
        contract_id=uuid4(),
        version=1,
        status=ContractStatus.ACTIVE,
        agent=AgentIdentity(agent_id="agent-k8s-1", agent_name="K8s Agent"),
        action=ActionRequest(
            action=action,
            target=target,
            namespace=namespace,
            parameters=parameters if parameters is not None else {"replicas": 2},
        ),
        constraints=ContractConstraints(
            requires_approval=False,
            max_executions=1,
            expires_in_seconds=600,
        ),
        policy_decision=PolicyDecision.ALLOW,
        digest="sha256:" + ("a" * 64),
        created_at=now,
        expires_at=now + timedelta(seconds=600),
    )


def _mock_apis(*, desired_replicas: int = 2) -> tuple[MagicMock, MagicMock, MagicMock]:
    core_api = MagicMock()
    apps_api = MagicMock()
    batch_api = MagicMock()
    core_api.list_namespaced_pod.return_value = SimpleNamespace(
        items=[
            SimpleNamespace(
                metadata=SimpleNamespace(name="demo-app-pod-1"),
                status=SimpleNamespace(phase="Running"),
            )
        ]
    )
    apps_api.read_namespaced_deployment.return_value = SimpleNamespace(
        metadata=SimpleNamespace(generation=2),
        spec=SimpleNamespace(replicas=desired_replicas),
        status=SimpleNamespace(
            observed_generation=2,
            updated_replicas=desired_replicas,
            ready_replicas=desired_replicas,
            available_replicas=desired_replicas,
        ),
    )
    return core_api, apps_api, batch_api


def test_restricted_job_enforces_security_context_limits_and_no_host_mounts() -> None:
    core_api, apps_api, batch_api = _mock_apis()
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
    )
    exec_id = uuid4()
    contract = _sample_contract(action="scale_deployment", parameters={"replicas": 2})

    job = adapter.build_restricted_job(
        contract=contract,
        execution_id=exec_id,
        timeout_seconds=45.0,
    )

    assert job.metadata.name == generated_job_name(exec_id)
    assert job.metadata.namespace == "demo"
    assert job.spec.active_deadline_seconds == 45
    assert job.spec.backoff_limit == 0

    pod_spec = job.spec.template.spec
    assert pod_spec.automount_service_account_token is False
    assert pod_spec.host_network is False
    assert pod_spec.host_pid is False
    assert pod_spec.host_ipc is False
    assert pod_spec.volumes == []
    assert pod_spec.security_context.run_as_non_root is True
    assert pod_spec.security_context.seccomp_profile.type == "RuntimeDefault"

    container = pod_spec.containers[0]
    assert container.image == DEFAULT_SANDBOX_IMAGE
    assert container.security_context.run_as_non_root is True
    assert container.security_context.allow_privilege_escalation is False
    assert container.security_context.read_only_root_filesystem is True
    assert container.security_context.capabilities.drop == ["ALL"]
    assert container.security_context.seccomp_profile.type == "RuntimeDefault"
    assert container.resources.limits == {"cpu": "250m", "memory": "128Mi"}


def test_actual_scale_and_restart_operations_via_apps_api() -> None:
    core_api, apps_api, batch_api = _mock_apis(desired_replicas=3)
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
        poll_interval_seconds=0.01,
        sleep=lambda _s: None,
    )

    scale_res = adapter.execute(
        _sample_contract(action="scale_deployment", parameters={"replicas": 3}),
        execution_id=uuid4(),
    )
    assert scale_res.status == ExecutionStatus.SUCCEEDED
    assert scale_res.result is not None
    assert scale_res.result["rollout_complete"] is True
    assert scale_res.result["desired_replicas"] == 3
    apps_api.patch_namespaced_deployment_scale.assert_called_once_with(
        name="demo-app",
        namespace="demo",
        body={"spec": {"replicas": 3}},
        _request_timeout=30,
    )

    restart_res = adapter.execute(
        _sample_contract(action="restart_deployment", parameters={}),
        execution_id=uuid4(),
    )
    assert restart_res.status == ExecutionStatus.SUCCEEDED
    assert restart_res.result is not None
    assert restart_res.result["rollout_complete"] is True
    apps_api.patch_namespaced_deployment.assert_called_once()
    patch_body = apps_api.patch_namespaced_deployment.call_args.kwargs["body"]
    assert "kubectl.kubernetes.io/restartedAt" in patch_body["spec"]["template"]["metadata"]["annotations"]


def test_adapter_blocks_invalid_deployment_targets_namespaces_and_params() -> None:
    core_api, apps_api, batch_api = _mock_apis()
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
    )

    bad_target = adapter.execute(
        _sample_contract(action="scale_deployment", target="deployment/other-app"),
        execution_id=uuid4(),
    )
    assert bad_target.status == ExecutionStatus.BLOCKED
    assert bad_target.error is not None and bad_target.error.code == ErrorCode.POLICY_BLOCKED

    bad_ns = adapter.execute(
        _sample_contract(action="get_pods", namespace="kube-system", parameters={}),
        execution_id=uuid4(),
    )
    assert bad_ns.status == ExecutionStatus.BLOCKED

    bad_param = adapter.execute(
        _sample_contract(
            action="scale_deployment",
            parameters={"replicas": 2, "image": "evil/root-shell:latest"},
        ),
        execution_id=uuid4(),
    )
    assert bad_param.status == ExecutionStatus.BLOCKED


def test_sandbox_job_cleanup_on_success_failure_and_preserved_on_timeout() -> None:
    core_api, apps_api, batch_api = _mock_apis()
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
        poll_interval_seconds=0.01,
        sleep=lambda _s: None,
    )

    # Success -> Job deleted
    batch_api.read_namespaced_job_status.return_value = SimpleNamespace(
        status=SimpleNamespace(succeeded=1, failed=0)
    )
    ok_id = uuid4()
    ok_res = adapter.execute_sandbox_job(contract=_sample_contract(), execution_id=ok_id)
    assert ok_res.status == ExecutionStatus.SUCCEEDED
    batch_api.delete_namespaced_job.assert_called_with(
        name=generated_job_name(ok_id),
        namespace="demo",
        propagation_policy="Background",
        _request_timeout=5,
    )

    # Failure -> Job deleted
    batch_api.delete_namespaced_job.reset_mock()
    batch_api.read_namespaced_job_status.return_value = SimpleNamespace(
        status=SimpleNamespace(succeeded=0, failed=1)
    )
    fail_id = uuid4()
    fail_res = adapter.execute_sandbox_job(contract=_sample_contract(), execution_id=fail_id)
    assert fail_res.status == ExecutionStatus.FAILED
    assert fail_res.error is not None and fail_res.error.details == {
        "workload_name": generated_job_name(fail_id)
    }
    batch_api.delete_namespaced_job.assert_called_once()

    # Timeout -> Job NOT deleted (outcome uncertain)
    batch_api.delete_namespaced_job.reset_mock()
    batch_api.read_namespaced_job_status.return_value = SimpleNamespace(
        status=SimpleNamespace(succeeded=0, failed=0)
    )
    ticks = iter([0.0, 0.5, 0.5, 1.5])
    adapter._monotonic = lambda: next(ticks)
    with pytest.raises(ExecutionTimeoutError):
        adapter.execute_sandbox_job(
            contract=_sample_contract(),
            execution_id=uuid4(),
            timeout_seconds=1.0,
        )
    batch_api.delete_namespaced_job.assert_not_called()


def test_adapter_connectivity_failure_maps_to_sandbox_unavailable_not_policy_blocked(
    isolated_test_database: Path,
) -> None:
    core_api, apps_api, batch_api = _mock_apis()
    core_api.list_namespaced_pod.side_effect = MaxRetryError(
        pool=None,
        url="http://127.0.0.1:50628/api/v1/namespaces/demo/pods",
    )
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
    )

    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = "get_pods"
    payload["action"]["target"] = "deployment/demo-app"
    payload["action"]["namespace"] = "demo"
    payload["action"]["parameters"] = {}
    payload["constraints"]["requires_approval"] = False

    with TestClient(app) as client:
        app.state.execution_adapter = adapter
        headers = get_test_admin_headers(client)
        contract = client.post("/api/v1/contracts", json=payload, headers=headers).json()
        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=headers,
        )
        execution = ExecutionResponse.model_validate(exec_resp.json())
        assert execution.status == ExecutionStatus.FAILED
        assert execution.error is not None
        assert execution.error.code == ErrorCode.SANDBOX_UNAVAILABLE
        assert execution.status != ExecutionStatus.BLOCKED


def test_unknown_execution_records_execution_unknown_audit_event_and_blocks_retry(
    isolated_test_database: Path,
) -> None:
    class TimeoutAdapter:
        def execute(self, contract, *, execution_id, timeout_seconds=30.0):
            raise ExecutionTimeoutError("Rollout status unknown.")

    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = "get_pods"
    payload["action"]["target"] = "deployment/demo-app"
    payload["action"]["namespace"] = "demo"
    payload["action"]["parameters"] = {}
    payload["constraints"]["requires_approval"] = False

    with TestClient(app) as client:
        app.state.execution_adapter = TimeoutAdapter()
        headers = get_test_admin_headers(client)
        contract = client.post("/api/v1/contracts", json=payload, headers=headers).json()

        first = ExecutionResponse.model_validate(
            client.post(
                "/api/v1/executions",
                json={"contract_id": contract["contract_id"]},
                headers=headers,
            ).json()
        )
        assert first.status == ExecutionStatus.UNKNOWN

        logs = AuditLogListResponse.model_validate(
            client.get(
                f"/api/v1/audit-logs?contract_id={contract['contract_id']}",
                headers=headers,
            ).json()
        )
        assert any(item.event_type == AuditEventType.EXECUTION_UNKNOWN for item in logs.items)
        assert not any(item.event_type == AuditEventType.EXECUTION_FAILED for item in logs.items)

        # Retry is refused without relaunching
        app.state.execution_adapter = LocalMockSandboxAdapter(available=True)
        retry = ExecutionResponse.model_validate(
            client.post(
                "/api/v1/executions",
                json={"contract_id": contract["contract_id"]},
                headers=headers,
            ).json()
        )
        assert retry.status == ExecutionStatus.BLOCKED
        assert retry.error is not None and retry.error.code == ErrorCode.EXECUTION_LIMIT_EXCEEDED


def test_centralized_adapter_factory_never_falls_back_to_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert isinstance(create_execution_adapter("mock"), LocalMockSandboxAdapter)

    monkeypatch.setenv("AGENTSHIELD_EXECUTOR", "kubernetes")
    monkeypatch.setenv("AGENTSHIELD_KUBECONFIG", "C:/nonexistent/agentshield_kubeconfig.yaml")
    with pytest.raises(SandboxUnavailableError):
        create_execution_adapter()

    with pytest.raises(RuntimeError):
        create_execution_adapter("invalid_mode")


def test_running_execution_recovery_reconciles_without_relaunching(
    isolated_test_database: Path,
) -> None:
    core_api, apps_api, batch_api = _mock_apis(desired_replicas=2)
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
    )

    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = "scale_deployment"
    payload["action"]["target"] = "deployment/demo-app"
    payload["action"]["namespace"] = "demo"
    payload["action"]["parameters"] = {"replicas": 2}
    payload["constraints"]["requires_approval"] = False

    with TestClient(app) as client:
        headers = get_test_admin_headers(client)
        contract = ContractResponse.model_validate(
            client.post("/api/v1/contracts", json=payload, headers=headers).json()
        )

    db = ContractDatabase(db_path=isolated_test_database)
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

    # Simulate completed sandbox job on recovery
    batch_api.read_namespaced_job_status.return_value = SimpleNamespace(
        status=SimpleNamespace(succeeded=1, failed=0, active=0)
    )
    service = ExecutionService(database=db, adapter=adapter)
    reconciled = service.reconcile_running_executions()
    assert len(reconciled) == 1
    assert reconciled[0].execution_id == interrupted_id
    assert reconciled[0].status == ExecutionStatus.SUCCEEDED

    # Must NEVER call create_namespaced_job or patch_namespaced_deployment_scale during recovery
    batch_api.create_namespaced_job.assert_not_called()
    apps_api.patch_namespaced_deployment_scale.assert_not_called()
    assert db.list_running_executions() == []


def test_missing_approval_still_blocks_restart_deployment_before_adapter(
    isolated_test_database: Path,
) -> None:
    core_api, apps_api, batch_api = _mock_apis()
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
    )

    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = "restart_deployment"
    payload["action"]["target"] = "deployment/demo-app"
    payload["action"]["namespace"] = "demo"
    payload["action"]["parameters"] = {}
    payload["constraints"]["requires_approval"] = False

    with TestClient(app) as client:
        app.state.execution_adapter = adapter
        headers = get_test_admin_headers(client)
        contract = client.post("/api/v1/contracts", json=payload, headers=headers).json()
        assert contract["policy_decision"] == "REVIEW"
        assert contract["status"] == "PENDING_APPROVAL"

        res = ExecutionResponse.model_validate(
            client.post(
                "/api/v1/executions",
                json={"contract_id": contract["contract_id"]},
                headers=headers,
            ).json()
        )
        assert res.status == ExecutionStatus.BLOCKED
        assert res.error is not None and res.error.code == ErrorCode.APPROVAL_REQUIRED
        apps_api.patch_namespaced_deployment.assert_not_called()


def test_end_to_end_execution_endpoint_with_kubernetes_adapter() -> None:
    core_api, apps_api, batch_api = _mock_apis(desired_replicas=2)
    adapter = KubernetesSandboxAdapter(
        core_api=core_api,
        apps_api=apps_api,
        batch_api=batch_api,
        namespace="demo",
        poll_interval_seconds=0.01,
        sleep=lambda _s: None,
    )

    payload = json.loads((FIXTURES_DIR / "contract_create.json").read_text(encoding="utf-8"))
    payload["action"]["action"] = "scale_deployment"
    payload["action"]["target"] = "deployment/demo-app"
    payload["action"]["namespace"] = "demo"
    payload["action"]["parameters"] = {"replicas": 2}
    payload["constraints"]["requires_approval"] = False

    with TestClient(app) as client:
        app.state.execution_adapter = adapter
        headers = get_test_admin_headers(client)
        contract = client.post("/api/v1/contracts", json=payload, headers=headers).json()
        exec_resp = client.post(
            "/api/v1/executions",
            json={"contract_id": contract["contract_id"]},
            headers=headers,
        )
        assert exec_resp.status_code == 201
        execution = ExecutionResponse.model_validate(exec_resp.json())
        assert execution.status == ExecutionStatus.SUCCEEDED
        assert execution.result is not None
        assert execution.result["sandbox_mode"] == "kubernetes"
        assert execution.result["rollout_complete"] is True
