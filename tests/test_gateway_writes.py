from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gateway.boundary import (
    POLICY_VERSION,
    Blocked,
    Gateway,
    ScaleDeploymentRequest,
    RestartDeploymentRequest,
    validate_tool_arguments,
)
from gateway.k8s_writes import KubernetesWriteAdapter, KubernetesWriteError


class Authority:
    def __init__(self, *, confirmed=True, allowed=("scale_deployment", "restart_deployment")):
        now = datetime.now(timezone.utc)
        self.payload = {
            "contract_id": "contract-x", "version": 1, "run_id": "contract-x",
            "policy_version": POLICY_VERSION, "status": "active", "confirmed": confirmed,
            "issued_at": now - timedelta(seconds=2), "expires_at": now + timedelta(minutes=5),
            "namespace": "demo", "deployment": "demo-app", "allowed_tools": allowed,
            "contract_digest": "sha256:abc",
        }
        self.currents = 0
        self.claims = []
        self.claimed_ids = set()
        self.lock = Lock()
        self.after_claim = None

    def current(self):
        self.currents += 1
        return self.payload

    def claim(self, action):
        with self.lock:
            if action.action_id in self.claimed_ids:
                return False
            self.claimed_ids.add(action.action_id)
            self.claims.append(action)
            if self.after_claim is not None:
                self.after_claim()
            return True


class Writer:
    def __init__(self):
        self.calls = []

    def scale(self, namespace, name, replicas):
        self.calls.append(("scale", namespace, name, replicas))
        return {"status": "complete", "rollout_complete": True}

    def restart(self, namespace, name):
        self.calls.append(("restart", namespace, name))
        return {"status": "complete", "rollout_complete": True}


@pytest.mark.parametrize("value", [0, 4, -1, True, 2.5, "2"])
def test_scale_arguments_reject_invalid_replicas(value):
    with pytest.raises(Blocked):
        validate_tool_arguments("scale_deployment", {
            "namespace": "demo", "name": "demo-app", "replicas": value,
        })


def test_write_validation_and_dispatch_fail_closed():
    authority, writer = Authority(), Writer()
    gateway = Gateway(authority, writer)
    for tool, args in (
        ("scale_deployment", {"namespace": "demo", "name": "demo-app", "replicas": 2, "extra": 1}),
        ("scale_deployment", {"namespace": "default", "name": "demo-app", "replicas": 2}),
        ("restart_deployment", {"namespace": "demo", "name": "other"}),
    ):
        with pytest.raises(Blocked):
            gateway.execute(None, tool, args)
    assert not authority.claims
    assert not writer.calls


def test_scale_write_claims_rechecks_then_dispatches():
    authority, writer = Authority(), Writer()
    result = Gateway(authority, writer).execute(None, "scale_deployment", {
        "namespace": "demo", "name": "demo-app", "replicas": 2,
    })
    assert result["status"] == "complete"
    assert len(authority.claims) == 1
    assert authority.currents == 2
    assert writer.calls == [("scale", "demo", "demo-app", 2)]


def test_unconfirmed_restart_waits_without_claim_or_dispatch():
    authority, writer = Authority(confirmed=False), Writer()
    result = Gateway(authority, writer).execute(None, "restart_deployment", {
        "namespace": "demo", "name": "demo-app",
    })
    assert result["status"] == "pending_review"
    assert not authority.claims and not writer.calls


@pytest.mark.parametrize("state_change", ["revoke", "expire"])
def test_authority_change_after_claim_aborts_before_dispatch(state_change):
    authority, writer = Authority(), Writer()
    events = []
    if state_change == "revoke":
        authority.after_claim = lambda: authority.payload.update(confirmed=False)
    else:
        authority.after_claim = lambda: authority.payload.update(
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
        )
    result = Gateway(authority, writer, audit=events.append).execute(
        None, "scale_deployment", {"namespace": "demo", "name": "demo-app", "replicas": 2}
    )
    assert result["status"] == "aborted_before_dispatch"
    assert events == ["aborted_before_dispatch"]
    assert len(authority.claims) == 1
    assert not writer.calls


def test_replay_and_concurrent_identical_requests_dispatch_once():
    authority, writer = Authority(), Writer()
    gateway = Gateway(authority, writer)
    args = {"namespace": "demo", "name": "demo-app", "replicas": 2}

    def execute():
        try:
            return gateway.execute(None, "scale_deployment", args)
        except Blocked:
            return None

    with ThreadPoolExecutor(max_workers=20) as pool:
        list(pool.map(lambda _: execute(), range(20)))
    assert len(authority.claims) == 1
    assert len(writer.calls) == 1


def test_action_id_is_stable_and_changes_with_arguments():
    ids = []
    for replicas in (2, 2, 3):
        authority, writer = Authority(), Writer()
        Gateway(authority, writer).execute(None, "scale_deployment", {
            "namespace": "demo", "name": "demo-app", "replicas": replicas,
        })
        ids.append(authority.claims[0].action_id)
    assert ids[0] == ids[1]
    assert ids[0] != ids[2]


def test_write_adapter_patches_exact_scale_and_restart_bodies():
    api = Mock()
    api.read_namespaced_deployment.return_value = SimpleNamespace(
        metadata=SimpleNamespace(generation=1),
        spec=SimpleNamespace(replicas=2),
        status=SimpleNamespace(observed_generation=1, updated_replicas=2,
                               ready_replicas=2, available_replicas=2),
    )
    adapter = KubernetesWriteAdapter(api)
    adapter.scale("demo", "demo-app", 2)
    assert api.patch_namespaced_deployment_scale.call_args.kwargs["body"] == {
        "spec": {"replicas": 2}
    }
    adapter.restart("demo", "demo-app")
    body = api.patch_namespaced_deployment.call_args.kwargs["body"]
    assert set(body["spec"]["template"]["metadata"]["annotations"]) == {
        "kubectl.kubernetes.io/restartedAt"
    }


def test_write_adapter_rejects_wrong_target_before_client_call():
    api = Mock()
    adapter = KubernetesWriteAdapter(api)
    with pytest.raises(KubernetesWriteError):
        adapter.scale("default", "demo-app", 2)
    with pytest.raises(KubernetesWriteError):
        adapter.restart("demo", "other")
    api.assert_not_called()


def test_write_adapter_requires_kubeconfig(monkeypatch):
    monkeypatch.delenv("GATEWAY_KUBECONFIG", raising=False)
    load = Mock()
    monkeypatch.setattr("gateway.k8s_writes.config.load_kube_config", load)
    with pytest.raises(KubernetesWriteError):
        KubernetesWriteAdapter.from_env()
    load.assert_not_called()


def test_incomplete_rollout_never_reports_complete():
    api = Mock()
    api.read_namespaced_deployment.return_value = SimpleNamespace(
        metadata=SimpleNamespace(generation=2), spec=SimpleNamespace(replicas=2),
        status=SimpleNamespace(observed_generation=1, updated_replicas=1,
                               ready_replicas=1, available_replicas=1),
    )
    clock = {"now": 0.0}
    def monotonic():
        clock["now"] += 0.5
        return clock["now"]
    adapter = KubernetesWriteAdapter(
        api, monotonic=monotonic, sleep=lambda _seconds: None,
        timeout_seconds=1,
    )
    result = adapter.scale("demo", "demo-app", 2)
    assert result["status"] == "timeout"
    assert result["rollout_complete"] is False
