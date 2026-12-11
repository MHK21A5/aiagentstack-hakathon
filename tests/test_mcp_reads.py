import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from itertools import count
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from gateway.boundary import (
    POLICY_VERSION,
    Action,
    DeploymentSnapshot,
    GetDeploymentRequest,
    KubernetesReader,
    LogsSnapshot,
    ReadLogsRequest,
)
from gateway.k8s_reads import KubernetesReadAdapter, KubeconfigNotConfigured, PodSummary
from gateway.mcp_server import (
    DEV_AUTHORITY_ENV,
    AuthorityProviderRequired,
    create_mcp_server,
    main,
)
from gateway.redact import redact


class CountingAdapter:
    def __init__(self) -> None:
        self.calls = 0
        self.requests: list[GetDeploymentRequest | ReadLogsRequest] = []

    def get_deployment(self, request: GetDeploymentRequest) -> DeploymentSnapshot:
        self.calls += 1
        self.requests.append(request)
        return DeploymentSnapshot(
            desired_replicas=1,
            ready_replicas=1,
            available_replicas=1,
            image="nginx:1.27-alpine",
            rollout_complete=True,
            pods=[PodSummary(name="demo-app-abc", phase="Running", restarts=0)],
        )

    def read_logs(self, request: ReadLogsRequest) -> LogsSnapshot:
        self.calls += 1
        self.requests.append(request)
        return LogsSnapshot(
            pod_name="demo-app-abc",
            log_lines_untrusted_data=['token="synthetic-do-not-leak"'],
            truncated=False,
        )


class CountingAuthority:
    def __init__(self) -> None:
        now = datetime.now(timezone.utc)
        self.record = {
            "contract_id": "contract-1",
            "version": 1,
            "run_id": "run-1",
            "policy_version": POLICY_VERSION,
            "status": "active",
            "confirmed": True,
            "issued_at": now - timedelta(minutes=1),
            "expires_at": now + timedelta(minutes=5),
            "namespace": "demo",
            "deployment": "demo-app",
            "allowed_tools": ("get_deployment", "read_logs"),
        }
        self.current_calls = 0
        self.claimed_actions: list[Action] = []

    def current(self) -> object:
        self.current_calls += 1
        return self.record

    def claim(self, action: Action) -> bool:
        self.claimed_actions.append(action)
        return True


def create_test_server(
    adapter: KubernetesReader,
    authority: CountingAuthority | None = None,
):
    action_ids = count(1)
    return create_mcp_server(
        adapter,
        authority_provider=authority or CountingAuthority(),
        action_id_factory=lambda: f"test-action-{next(action_ids)}",
    )


@pytest.mark.parametrize(
    "text",
    [
        "Bearer synthetic-do-not-leak",
        "Authorization: Basic synthetic-do-not-leak",
        'password="synthetic-do-not-leak"',
        "token=synthetic-do-not-leak",
        '{"secret": "synthetic-do-not-leak"}',
        'api_key = "synthetic-do-not-leak"',
        "password=top secret here",
        "opaque=" + "QUJD" * 12,
        "opaque=" + "0123456789abcdef" * 3,
    ],
)
def test_redact_masks_credential_shapes(text):
    cleaned = redact(text)

    assert "synthetic-do-not-leak" not in cleaned
    assert "top secret here" not in cleaned
    assert "QUJD" * 12 not in cleaned
    assert "0123456789abcdef" * 3 not in cleaned


def test_redact_preserves_json_authorization_pair():
    cleaned = redact(
        '{"Authorization": "Bearer synthetic-do-not-leak", "safe": "value"}'
    )

    assert json.loads(cleaned) == {
        "Authorization": "[REDACTED]",
        "safe": "value",
    }


def test_kubeconfig_is_required_and_no_default_is_loaded(monkeypatch):
    monkeypatch.delenv("GATEWAY_KUBECONFIG", raising=False)
    load_config = Mock()
    monkeypatch.setattr("gateway.k8s_reads.config.load_kube_config", load_config)

    with pytest.raises(KubeconfigNotConfigured):
        KubernetesReadAdapter.from_env()

    load_config.assert_not_called()


def test_kubernetes_reads_use_target_selector_and_redact_logs():
    apps_api = Mock()
    apps_api.read_namespaced_deployment.return_value = SimpleNamespace(
        metadata=SimpleNamespace(generation=2),
        spec=SimpleNamespace(
            replicas=1,
            template=SimpleNamespace(
                spec=SimpleNamespace(
                    containers=[SimpleNamespace(name="demo-app", image="nginx:1.27-alpine")]
                )
            ),
        ),
        status=SimpleNamespace(
            observed_generation=2,
            updated_replicas=1,
            ready_replicas=1,
            available_replicas=1,
        ),
    )
    pod = SimpleNamespace(
        metadata=SimpleNamespace(name="demo-app-abc"),
        status=SimpleNamespace(
            phase="Running",
            container_statuses=[SimpleNamespace(restart_count=2)],
        ),
    )
    core_api = Mock()
    core_api.list_namespaced_pod.return_value = SimpleNamespace(items=[pod])
    core_api.read_namespaced_pod_log.return_value = (
        'Authorization: Bearer synthetic-do-not-leak\n'
        '{"token": "synthetic-do-not-leak"}\n'
    )
    adapter = KubernetesReadAdapter(apps_api, core_api)

    deployment = adapter.get_deployment(GetDeploymentRequest(namespace="demo", name="demo-app"))
    logs = adapter.read_logs(
        ReadLogsRequest(namespace="demo", deployment="demo-app", tail_lines=15)
    )

    assert deployment.rollout_complete is True
    assert deployment.desired_replicas == 1
    assert deployment.ready_replicas == 1
    assert deployment.available_replicas == 1
    assert deployment.image == "nginx:1.27-alpine"
    assert deployment.pods[0].phase == "Running"
    assert deployment.pods[0].restarts == 2
    apps_api.read_namespaced_deployment.assert_called_once_with(
        name="demo-app",
        namespace="demo",
    )
    assert all(
        call.kwargs["label_selector"] == "app=demo-app"
        for call in core_api.list_namespaced_pod.call_args_list
    )
    core_api.read_namespaced_pod_log.assert_called_once_with(
        name="demo-app-abc",
        namespace="demo",
        tail_lines=15,
        limit_bytes=65_536,
    )
    assert logs.pod_name == "demo-app-abc"
    assert logs.truncated is False
    assert "synthetic-do-not-leak" not in "\n".join(logs.log_lines_untrusted_data)


@pytest.mark.parametrize(
    ("observed_generation", "updated_replicas", "ready_replicas"),
    [(1, 1, 1), (2, 0, 1), (2, 1, 0)],
)
def test_rollout_requires_current_generation_and_matching_replicas(
    observed_generation: int,
    updated_replicas: int,
    ready_replicas: int,
):
    apps_api = Mock()
    apps_api.read_namespaced_deployment.return_value = SimpleNamespace(
        metadata=SimpleNamespace(generation=2),
        spec=SimpleNamespace(
            replicas=1,
            template=SimpleNamespace(
                spec=SimpleNamespace(
                    containers=[SimpleNamespace(name="demo-app", image="nginx:1.27-alpine")]
                )
            ),
        ),
        status=SimpleNamespace(
            observed_generation=observed_generation,
            updated_replicas=updated_replicas,
            ready_replicas=ready_replicas,
            available_replicas=1,
        ),
    )
    core_api = Mock()
    core_api.list_namespaced_pod.return_value = SimpleNamespace(items=[])

    snapshot = KubernetesReadAdapter(apps_api, core_api).get_deployment(
        GetDeploymentRequest(namespace="demo", name="demo-app")
    )

    assert snapshot.rollout_complete is False


def test_log_response_is_capped_and_marked_truncated():
    pod = SimpleNamespace(
        metadata=SimpleNamespace(name="demo-app-abc"),
        status=SimpleNamespace(phase="Running"),
    )
    core_api = Mock()
    core_api.list_namespaced_pod.return_value = SimpleNamespace(items=[pod])
    core_api.read_namespaced_pod_log.return_value = "line\n" * 20_000
    adapter = KubernetesReadAdapter(Mock(), core_api)

    logs = adapter.read_logs(
        ReadLogsRequest(namespace="demo", deployment="demo-app", tail_lines=100)
    )

    assert logs.truncated is True
    assert len("\n".join(logs.log_lines_untrusted_data).encode("utf-8")) <= 65_536


def test_server_binds_loopback_and_registers_only_two_strict_tools():
    server = create_test_server(CountingAdapter())
    tools = asyncio.run(server.list_tools())

    assert server.settings.host == "127.0.0.1"
    assert {tool.name for tool in tools} == {"get_deployment", "read_logs"}
    assert all(tool.inputSchema["additionalProperties"] is False for tool in tools)
    assert all("action_id" not in tool.inputSchema["properties"] for tool in tools)


def test_server_requires_provider_unless_explicit_dev_mode(monkeypatch):
    monkeypatch.delenv(DEV_AUTHORITY_ENV, raising=False)
    with pytest.raises(AuthorityProviderRequired):
        create_mcp_server(
            CountingAdapter(),
            action_id_factory=lambda: "trusted-id",
        )

    monkeypatch.setenv(DEV_AUTHORITY_ENV, "1")
    server = create_mcp_server(CountingAdapter())
    assert {tool.name for tool in asyncio.run(server.list_tools())} == {
        "get_deployment",
        "read_logs",
    }


def test_main_refuses_to_start_before_loading_kubeconfig_without_provider(monkeypatch):
    monkeypatch.delenv(DEV_AUTHORITY_ENV, raising=False)
    load_adapter = Mock()
    monkeypatch.setattr("gateway.mcp_server.KubernetesReadAdapter.from_env", load_adapter)

    with pytest.raises(AuthorityProviderRequired):
        main()

    load_adapter.assert_not_called()


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("not_registered", {}),
        ("get_deployment", {"namespace": "demo", "name": "demo-app", "extra": "value"}),
    ],
)
def test_mcp_rejects_unknown_or_extra_arguments_before_adapter(tool, arguments):
    adapter = CountingAdapter()
    authority = CountingAuthority()
    server = create_test_server(adapter, authority)

    with pytest.raises(ToolError):
        asyncio.run(server.call_tool(tool, arguments))

    assert adapter.calls == 0
    assert authority.current_calls == 0
    assert authority.claimed_actions == []


def test_mcp_tools_dispatch_only_after_current_and_claim():
    adapter = CountingAdapter()
    authority = CountingAuthority()
    server = create_test_server(adapter, authority)

    deployment_result = asyncio.run(
        server.call_tool(
            "get_deployment",
            {"namespace": "demo", "name": "demo-app"},
        )
    )
    logs_result = asyncio.run(
        server.call_tool(
            "read_logs",
            {"namespace": "demo", "deployment": "demo-app"},
        )
    )

    assert isinstance(deployment_result, tuple)
    assert deployment_result[1]["decision"] == "ALLOW"
    assert isinstance(logs_result, tuple)
    assert logs_result[1]["decision"] == "ALLOW"
    assert "log_lines_untrusted_data" in logs_result[1]
    assert "synthetic-do-not-leak" not in str(logs_result[1])
    assert authority.current_calls == 2
    assert [action.tool for action in authority.claimed_actions] == [
        "get_deployment",
        "read_logs",
    ]
    assert adapter.calls == 2


@pytest.mark.parametrize("tail_lines", [True, 1.0, "1", 0, 201])
def test_mcp_preserves_tail_value_for_gateway_validation(tail_lines):
    adapter = CountingAdapter()
    authority = CountingAuthority()
    server = create_test_server(adapter, authority)

    result = asyncio.run(
        server.call_tool(
            "read_logs",
            {
                "namespace": "demo",
                "deployment": "demo-app",
                "tail_lines": tail_lines,
            },
        )
    )

    assert isinstance(result, tuple)
    assert result[1]["decision"] == "BLOCK"
    assert result[1]["reason_code"] == "invalid_arguments"
    assert adapter.calls == 0
    assert authority.current_calls == 0
    assert authority.claimed_actions == []


@pytest.mark.skipif(
    not os.environ.get("GATEWAY_KUBECONFIG"),
    reason="requires GATEWAY_KUBECONFIG for the live Minikube cluster",
)
def test_live_cluster_reads_both_tools():
    server = create_test_server(KubernetesReadAdapter.from_env())
    deployment_result = asyncio.run(
        server.call_tool(
            "get_deployment",
            {"namespace": "demo", "name": "demo-app"},
        )
    )
    logs_result = asyncio.run(
        server.call_tool(
            "read_logs",
            {"namespace": "demo", "deployment": "demo-app"},
        )
    )

    assert isinstance(deployment_result, tuple)
    assert deployment_result[1]["decision"] == "ALLOW"
    assert deployment_result[1]["deployment"] == "demo-app"
    assert isinstance(logs_result, tuple)
    assert logs_result[1]["decision"] == "ALLOW"
    assert logs_result[1]["pod_name"]
