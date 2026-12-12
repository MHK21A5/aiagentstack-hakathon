from uuid import UUID
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from gateway.authority_http import AuthorityHttpError
from gateway.boundary import POLICY_VERSION, DeploymentSnapshot
from gateway.execute_api import ExecuteRequest, create_execute_app
from gateway.k8s_reads import KubernetesReadAdapter
from gateway.k8s_writes import KubernetesWriteAdapter

SECRET = "execute-api-test-secret"


def test_execute_request_accepts_json_uuid_string_and_strict_gateway_arguments():
    request = ExecuteRequest.model_validate({
        "contract_id": "239000fd-e681-4d1f-aebf-09c58a9400c0",
        "tool": "scale_deployment",
        "arguments": {"namespace": "demo", "name": "demo-app", "replicas": 2},
    })
    assert request.contract_id == UUID("239000fd-e681-4d1f-aebf-09c58a9400c0")


def test_execute_request_rejects_extra_envelope_fields():
    with pytest.raises(ValidationError):
        ExecuteRequest.model_validate({
            "contract_id": "239000fd-e681-4d1f-aebf-09c58a9400c0",
            "tool": "scale_deployment",
            "arguments": {"namespace": "demo", "name": "demo-app", "replicas": 2},
            "secret": "not-allowed",
        })


class FakeReader:
    def __init__(self):
        self.calls = 0

    def get_deployment(self, _arguments):
        self.calls += 1
        return DeploymentSnapshot(
            desired_replicas=1,
            ready_replicas=1,
            available_replicas=1,
            image="demo:test",
            rollout_complete=True,
            pods=[],
        )

    def read_logs(self, _arguments):
        raise AssertionError("read_logs is not expected in this test")


class FakeWriter:
    def __init__(self):
        self.calls = 0

    def scale(self, *_args):
        self.calls += 1
        raise AssertionError("read execution must not dispatch a write")

    def restart(self, *_args):
        self.calls += 1
        raise AssertionError("read execution must not dispatch a write")


def _authority():
    now = datetime.now(timezone.utc)
    return {
        "contract_id": "monitor-contract",
        "version": 1,
        "run_id": "monitor-contract",
        "policy_version": POLICY_VERSION,
        "status": "active",
        "confirmed": True,
        "issued_at": now - timedelta(seconds=1),
        "expires_at": now + timedelta(minutes=10),
        "namespace": "demo",
        "deployment": "demo-app",
        "allowed_tools": ("get_deployment",),
        "contract_digest": "sha256:monitor",
    }


def _configure_execute_app(monkeypatch, provider):
    monkeypatch.setenv("GATEWAY_SHARED_SECRET", SECRET)
    monkeypatch.setenv("AGENTSHIELD_BACKEND_URL", "http://backend:8000")
    reader, writer = FakeReader(), FakeWriter()
    monkeypatch.setattr(KubernetesReadAdapter, "from_env", classmethod(lambda cls: reader))
    monkeypatch.setattr(KubernetesWriteAdapter, "from_env", classmethod(lambda cls: writer))
    monkeypatch.setattr("gateway.execute_api.HttpAuthorityProvider", lambda *_args: provider)
    return reader, writer
    return reader, writer


@pytest.mark.parametrize("headers", [{}, {"X-Gateway-Secret": "incorrect"}])
def test_private_execute_requires_gateway_secret(monkeypatch, headers):
    provider = Mock()
    _configure_execute_app(monkeypatch, provider)
    body = {
        "contract_id": "00000000-0000-4000-8000-000000000000",
        "tool": "get_deployment",
        "arguments": {"namespace": "demo", "name": "demo-app"},
    }
    with TestClient(create_execute_app()) as client:
        response = client.post("/internal/v1/execute", json=body, headers=headers)
    assert response.status_code == 401
    provider.current.assert_not_called()


def test_private_execute_read_claims_and_never_dispatches_write(monkeypatch):
    reader, writer = FakeReader(), FakeWriter()
    actions = []

    class Provider:
        def current(self):
            return _authority()

        def claim(self, action):
            actions.append(action)
            return True

    reader, writer = _configure_execute_app(monkeypatch, Provider())
    body = {
        "contract_id": "00000000-0000-4000-8000-000000000000",
        "tool": "get_deployment",
        "arguments": {"namespace": "demo", "name": "demo-app"},
    }
    with TestClient(create_execute_app()) as client:
        for _ in range(2):
            response = client.post(
                "/internal/v1/execute",
                json=body,
                headers={"X-Gateway-Secret": SECRET},
            )
            assert response.status_code == 200
            assert response.json()["decision"] == "ALLOW"
    assert len(actions) == 2
    assert all(action.tool == "get_deployment" for action in actions)
    assert reader.calls == 2
    assert writer.calls == 0


@pytest.mark.parametrize("reason_code", ["CONTRACT_REVOKED", "CONTRACT_EXPIRED"])
def test_private_execute_blocks_revoked_or_expired_authority_without_adapter_dispatch(
    monkeypatch, reason_code
):
    reader, writer = FakeReader(), FakeWriter()

    class RevokedProvider:
        def current(self):
            raise AuthorityHttpError("authority current request was denied", reason_code)

        def claim(self, _action):
            raise AssertionError("revoked authority must not be claimed")

    reader, writer = _configure_execute_app(monkeypatch, RevokedProvider())
    body = {
        "contract_id": "00000000-0000-4000-8000-000000000000",
        "tool": "get_deployment",
        "arguments": {"namespace": "demo", "name": "demo-app"},
    }
    with TestClient(create_execute_app()) as client:
        response = client.post(
            "/internal/v1/execute",
            json=body,
            headers={"X-Gateway-Secret": SECRET},
        )
    assert response.status_code == 200
    assert response.json() == {
        "status": "blocked",
        "reason_code": reason_code,
    }
    assert reader.calls == 0
    assert writer.calls == 0
