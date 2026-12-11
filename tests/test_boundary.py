"""Synthetic test doubles only; these are NOT a production trust mechanism."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from gateway.boundary import (
    Blocked,
    DeploymentSnapshot,
    DispatchOutcomeUnknown,
    Gateway,
    GetDeploymentRequest,
    GetDeploymentResult,
    LogsSnapshot,
    ReadLogsRequest,
    ReadLogsResult,
)

NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)
_UNSET = object()


@pytest.fixture
def boundary():
    record = dict(contract_id="contract-1", version=1, run_id="run-1",
                  policy_version="read-v1", status="active", confirmed=True,
                  issued_at=NOW, expires_at=NOW + timedelta(minutes=30),
                  namespace="demo", deployment="demo-app",
                  allowed_tools=("get_deployment", "read_logs"))
    provider = Mock()
    provider.current.return_value = record
    provider.claim.return_value = True
    adapter = Mock()
    adapter.get_deployment.return_value = DeploymentSnapshot(
        desired_replicas=1,
        ready_replicas=1,
        available_replicas=1,
        image="nginx:1.27-alpine",
        rollout_complete=True,
        pods=[],
    )
    adapter.read_logs.return_value = LogsSnapshot(
        pod_name="demo-app-abc",
        log_lines_untrusted_data=["token=synthetic-do-not-leak"],
        truncated=False,
    )
    return Gateway(provider, adapter, lambda: NOW), provider, adapter, record


def execute(
    gateway: Gateway,
    tool: str = "get_deployment",
    arguments: object = _UNSET,
) -> GetDeploymentResult | ReadLogsResult:
    if arguments is _UNSET:
        arguments = (
            {"namespace": "demo", "name": "demo-app"}
            if tool == "get_deployment"
            else {"namespace": "demo", "deployment": "demo-app", "tail_lines": 12}
        )
    return gateway.execute("action-1", tool, arguments)


def test_allowed_read_claims_exact_action_before_dispatch(boundary):
    gateway, provider, adapter, _ = boundary
    order = Mock()
    order.attach_mock(provider, "authority")
    order.attach_mock(adapter, "adapter")
    result = execute(gateway)
    assert result.decision == "ALLOW"
    assert result.deployment == "demo-app"
    assert [call[0] for call in order.mock_calls] == [
        "authority.current", "authority.claim", "adapter.get_deployment"]
    action = provider.claim.call_args.args[0]
    assert action.model_dump() == dict(
        action_id="action-1", contract_id="contract-1", contract_version=1,
        run_id="run-1", policy_version="read-v1", tool="get_deployment",
        arguments={"namespace": "demo", "name": "demo-app"})
    adapter.get_deployment.assert_called_once_with(
        GetDeploymentRequest(namespace="demo", name="demo-app")
    )


def test_read_logs_claims_exact_action_before_dispatch(boundary):
    gateway, provider, adapter, _ = boundary
    order = Mock()
    order.attach_mock(provider, "authority")
    order.attach_mock(adapter, "adapter")

    result = execute(gateway, tool="read_logs")

    assert isinstance(result, ReadLogsResult)
    assert result.decision == "ALLOW"
    assert result.pod_name == "demo-app-abc"
    assert "synthetic-do-not-leak" not in "\n".join(result.log_lines_untrusted_data)
    assert [call[0] for call in order.mock_calls] == [
        "authority.current", "authority.claim", "adapter.read_logs"]
    action = provider.claim.call_args.args[0]
    assert action.model_dump() == dict(
        action_id="action-1",
        contract_id="contract-1",
        contract_version=1,
        run_id="run-1",
        policy_version="read-v1",
        tool="read_logs",
        arguments={"namespace": "demo", "deployment": "demo-app", "tail_lines": 12},
    )
    adapter.read_logs.assert_called_once_with(
        ReadLogsRequest(namespace="demo", deployment="demo-app", tail_lines=12)
    )


@pytest.mark.parametrize("tool", ["get_deployment", "read_logs"])
def test_refused_claim_never_dispatches_either_tool(boundary, tool):
    gateway, provider, adapter, _ = boundary
    provider.claim.return_value = False

    with pytest.raises(Blocked, match="^authority_or_claim_denied$"):
        execute(gateway, tool=tool)

    provider.current.assert_called_once()
    provider.claim.assert_called_once()
    assert adapter.mock_calls == []


@pytest.mark.parametrize("tool", ["get_deployment", "read_logs"])
def test_expired_authority_never_dispatches_either_tool(boundary, tool):
    gateway, provider, adapter, record = boundary
    record["expires_at"] = NOW

    with pytest.raises(Blocked, match="^authority_or_claim_denied$"):
        execute(gateway, tool=tool)

    provider.current.assert_called_once()
    provider.claim.assert_not_called()
    assert adapter.mock_calls == []


@pytest.mark.parametrize("arguments", [
    {}, None, [], {"namespace": "other", "name": "demo-app"},
    {"namespace": "demo", "name": "other"},
    {"namespace": 1, "name": "demo-app"},
    {"namespace": "demo", "name": "demo-app", "contract_id": "admin"},
    {"namespace": "demo", "name": "demo-app", "identity": "admin"},
    {"namespace": "demo", "name": "demo-app", "replicas": 2},
])
def test_invalid_arguments_never_dispatch(boundary, arguments):
    gateway, provider, adapter, _ = boundary
    with pytest.raises(Blocked):
        execute(gateway, arguments=arguments)
    provider.claim.assert_not_called()
    assert adapter.mock_calls == []


@pytest.mark.parametrize("arguments", [
    {},
    None,
    [],
    {"namespace": "other", "deployment": "demo-app"},
    {"namespace": "demo", "deployment": "other"},
    {"namespace": "demo", "deployment": "demo-app", "tail_lines": 0},
    {"namespace": "demo", "deployment": "demo-app", "tail_lines": 201},
    {"namespace": "demo", "deployment": "demo-app", "unexpected": True},
])
def test_invalid_read_logs_arguments_never_reach_authority_or_adapter(boundary, arguments):
    gateway, provider, adapter, _ = boundary

    with pytest.raises(Blocked, match="^invalid_arguments$"):
        execute(gateway, tool="read_logs", arguments=arguments)

    provider.current.assert_not_called()
    provider.claim.assert_not_called()
    assert adapter.mock_calls == []


@pytest.mark.parametrize("tool", ["scale_deployment", "restart_deployment",
                                  "exec", "delete", "", "GET_DEPLOYMENT"])
def test_unknown_tools_never_dispatch(boundary, tool):
    gateway, provider, adapter, _ = boundary
    with pytest.raises(Blocked):
        execute(gateway, tool=tool)
    provider.current.assert_not_called()
    assert adapter.mock_calls == []


@pytest.mark.parametrize("patch", [
    {"status": "revoked"}, {"confirmed": False}, {"confirmed": 1},
    {"version": True}, {"version": "1"}, {"version": 0},
    {"expires_at": NOW}, {"expires_at": NOW - timedelta(seconds=1)},
    {"expires_at": NOW + timedelta(minutes=31)},
    {"issued_at": NOW + timedelta(seconds=1)},
    {"issued_at": NOW.replace(tzinfo=None)}, {"policy_version": "other"},
    {"namespace": "other"}, {"deployment": "other"}, {"allowed_tools": ()},
    {"extra": "unexpected"},
])
def test_invalid_authority_never_dispatch(boundary, patch):
    gateway, provider, adapter, record = boundary
    record.update(patch)
    with pytest.raises(Blocked):
        execute(gateway)
    provider.claim.assert_not_called()
    assert adapter.mock_calls == []


@pytest.mark.parametrize("raw", [None, {}, "invalid"])
def test_missing_malformed_authority(boundary, raw):
    gateway, provider, adapter, _ = boundary
    provider.current.return_value = raw
    with pytest.raises(Blocked):
        execute(gateway)
    assert adapter.mock_calls == []


@pytest.mark.parametrize("operation", ["current", "claim"])
def test_store_failure_is_closed_and_sanitized(boundary, operation):
    gateway, provider, adapter, _ = boundary
    getattr(provider, operation).side_effect = RuntimeError("sensitive backend payload")
    with pytest.raises(Blocked, match="^authority_or_claim_denied$"):
        execute(gateway)
    assert adapter.mock_calls == []


@pytest.mark.parametrize("claim", [False, None, 1, "true"])
def test_refused_or_malformed_claim_never_dispatches(boundary, claim):
    gateway, provider, adapter, _ = boundary
    provider.claim.return_value = claim
    with pytest.raises(Blocked):
        execute(gateway)
    assert adapter.mock_calls == []


def test_replay_denied_by_provider_is_not_dispatched(boundary):
    gateway, provider, adapter, _ = boundary
    provider.claim.side_effect = [True, False]
    execute(gateway)
    with pytest.raises(Blocked):
        execute(gateway, tool="read_logs")
    assert adapter.get_deployment.call_count == 1


def test_dispatch_failure_is_unknown_without_retry(boundary):
    gateway, provider, adapter, _ = boundary
    adapter.get_deployment.side_effect = TimeoutError("sensitive cluster payload")
    with pytest.raises(DispatchOutcomeUnknown, match="^dispatch_outcome_unknown$"):
        execute(gateway)
    assert provider.claim.call_count == adapter.get_deployment.call_count == 1
