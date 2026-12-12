from __future__ import annotations

import httpx
import pytest

from gateway.authority_http import AuthorityHttpError, HttpAuthorityProvider
from gateway.boundary import Action, GetDeploymentRequest
from gateway.mcp_server import AuthorityProviderRequired, _resolve_authority

SECRET = "do-not-leak-http-secret"


def _provider() -> HttpAuthorityProvider:
    return HttpAuthorityProvider(
        "http://backend:8000",
        SECRET,
        "00000000-0000-4000-8000-000000000001",
    )


def _action() -> Action:
    return Action(
        action_id="http-test-action",
        contract_id="00000000-0000-4000-8000-000000000001",
        contract_version=1,
        run_id="00000000-0000-4000-8000-000000000001",
        policy_version="read-v1",
        tool="get_deployment",
        arguments=GetDeploymentRequest(namespace="demo", name="demo-app"),
    )


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"reason_code": "UNAUTHORIZED"}),
        httpx.Response(404, json={"reason_code": "CONTRACT_NOT_FOUND"}),
        httpx.Response(503, json={"detail": "private internal body"}),
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json=["not", "an", "object"]),
    ],
)
def test_current_fails_closed_for_http_errors_and_bad_json(monkeypatch, response):
    monkeypatch.setattr(httpx, "request", lambda *args, **kwargs: response)
    with pytest.raises(AuthorityHttpError) as raised:
        _provider().current()
    assert SECRET not in str(raised.value)
    assert "private internal body" not in str(raised.value)


def test_current_preserves_only_allowlisted_lifecycle_reason(monkeypatch):
    monkeypatch.setattr(
        httpx,
        "request",
        lambda *args, **kwargs: httpx.Response(
            409, json={"reason_code": "CONTRACT_REVOKED"}
        ),
    )
    with pytest.raises(AuthorityHttpError) as revoked:
        _provider().current()
    assert revoked.value.reason_code == "CONTRACT_REVOKED"

    monkeypatch.setattr(
        httpx,
        "request",
        lambda *args, **kwargs: httpx.Response(
            409, json={"reason_code": "PRIVATE_BACKEND_DETAIL"}
        ),
    )
    with pytest.raises(AuthorityHttpError) as unknown:
        _provider().current()
    assert unknown.value.reason_code == "AUTHORITY_UNAVAILABLE"
    assert "PRIVATE_BACKEND_DETAIL" not in str(unknown.value)


def test_timeout_fails_closed_without_leaking_secret(monkeypatch):
    def timeout(*args, **kwargs):
        raise httpx.TimeoutException(f"timeout contained {SECRET}")

    monkeypatch.setattr(httpx, "request", timeout)
    with pytest.raises(AuthorityHttpError) as raised:
        _provider().current()
    assert SECRET not in str(raised.value)
    assert SECRET not in repr(_provider())


def test_claim_conflict_returns_false(monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *args, **kwargs: httpx.Response(409, json={"reason_code": "ACTION_ALREADY_CLAIMED"}))
    assert _provider().claim(_action()) is False


def test_claim_requires_exact_success_response(monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *args, **kwargs: httpx.Response(200, json={"claimed": True}))
    assert _provider().claim(_action()) is True
    monkeypatch.setattr(httpx, "request", lambda *args, **kwargs: httpx.Response(200, json={"claimed": False}))
    with pytest.raises(AuthorityHttpError):
        _provider().claim(_action())


def test_provider_sends_secret_only_as_header_and_uses_no_retries(monkeypatch):
    calls = []

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return httpx.Response(200, json={"claimed": True})

    monkeypatch.setattr(httpx, "request", request)
    assert _provider().claim(_action()) is True
    assert len(calls) == 1
    assert calls[0][2]["headers"] == {"X-Gateway-Secret": SECRET}
    assert SECRET not in calls[0][1]
    assert SECRET not in str(calls[0][2].get("json"))


def test_backend_configuration_selects_http_provider_and_private_contract_id(monkeypatch):
    monkeypatch.setenv("AGENTSHIELD_BACKEND_URL", "http://backend:8000")
    monkeypatch.setenv("GATEWAY_SHARED_SECRET", SECRET)
    monkeypatch.setenv("AGENTSHIELD_CONTRACT_ID", "00000000-0000-4000-8000-000000000001")
    monkeypatch.delenv("AGENTSHIELD_DEV_AUTHORITY", raising=False)
    provider, id_factory = _resolve_authority(None, None)
    assert isinstance(provider, HttpAuthorityProvider)
    assert provider._contract_id == "00000000-0000-4000-8000-000000000001"
    assert id_factory().startswith("gateway-")


def test_backend_url_without_secret_or_contract_id_refuses_startup(monkeypatch):
    monkeypatch.setenv("AGENTSHIELD_BACKEND_URL", "http://backend:8000")
    monkeypatch.delenv("GATEWAY_SHARED_SECRET", raising=False)
    monkeypatch.setenv("AGENTSHIELD_CONTRACT_ID", "00000000-0000-4000-8000-000000000001")
    monkeypatch.setenv("AGENTSHIELD_DEV_AUTHORITY", "1")
    with pytest.raises(AuthorityProviderRequired) as raised:
        _resolve_authority(None, None)
    assert SECRET not in str(raised.value)
