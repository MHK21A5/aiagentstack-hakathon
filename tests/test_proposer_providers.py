from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.services.proposers.config import (
    ProviderConfig,
    ProviderConfigurationError,
    load_provider_configs,
)
from app.services.proposers.providers import (
    create_proposer,
    InvalidModelOutput,
    OllamaProposer,
    OpenAICompatProposer,
    ProviderFailure,
    RulesProposer,
)
from app.services.proposers.validation import EvidenceSummary


def _run(awaitable):
    return asyncio.run(awaitable)


@pytest.fixture(autouse=True)
def fake_provider_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROPOSER_TEST_KEY", "TEST-ONLY-FAKE-KEY")


def _evidence() -> EvidenceSummary:
    return EvidenceSummary(
        desired=2,
        ready=1,
        available=1,
        updated=None,
        image="demo-app:v1",
        pods=[{"phase": "Running", "restart_count": 0}],
    )


def _proposal() -> dict:
    return {
        "observation": "one replica is ready",
        "proposed_action": "scale_deployment",
        "replicas": 2,
        "explanation": "demo heuristic",
        "confidence": "medium",
    }


def _openai_response(proposal: dict | None = None) -> dict:
    return {"choices": [{"message": {"content": json.dumps(proposal or _proposal())}}]}


def test_provider_configuration_accepts_rules_ollama_and_free_model_shape() -> None:
    providers = load_provider_configs(
        json.dumps(
            [
                {"id": "rules-local", "kind": "rules"},
                {
                    "id": "ollama-local",
                    "kind": "ollama",
                    "base_url": "http://host.docker.internal:11434",
                    "model": "local-model",
                },
                {
                    "id": "freemodel",
                    "kind": "openai_compat",
                    "base_url": "https://freemodel.in/v1",
                    "model": "operator-selected-model",
                    "api_key_env": "FREEMODEL_API_KEY",
                },
            ]
        )
    )
    assert [provider.kind for provider in providers] == ["rules", "ollama", "openai_compat"]
    assert providers[2].base_url == "https://freemodel.in/v1"
    assert providers[2].api_key_env == "FREEMODEL_API_KEY"


@pytest.mark.parametrize(
    "document",
    [
        [{"id": "bad", "kind": "ollama", "base_url": "https://user:pass@example.com", "model": "m"}],
        [{"id": "bad", "kind": "ollama", "base_url": "http://example.com", "model": "m"}],
        [{"id": "bad", "kind": "openai_compat", "base_url": "http://provider", "model": "m", "api_key_env": "API_KEY"}],
        [{"id": "bad", "kind": "ollama", "base_url": "http://localhost:11434?token=fake", "model": "m"}],
        [{"id": "same", "kind": "rules"}, {"id": "same", "kind": "rules"}],
        [{"id": "bad", "kind": "unknown"}],
        [{"id": "bad", "kind": "ollama", "base_url": "http://localhost:11434", "model": "m", "unexpected": "value"}],
    ],
)
def test_bad_provider_configuration_fails_without_echoing_values(document: list) -> None:
    raw = json.dumps(document)
    with pytest.raises(ProviderConfigurationError) as exc_info:
        load_provider_configs(raw)
    assert raw not in str(exc_info.value)
    assert "fake" not in str(exc_info.value)


def test_openai_compat_uses_header_structured_output_and_sanitized_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}
    token = "TEST-ONLY-FAKE-KEY"
    monkeypatch.setenv("FREEMODEL_API_KEY", token)

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_openai_response())

    provider = OpenAICompatProposer(
        ProviderConfig(
            id="freemodel",
            kind="openai_compat",
            base_url="https://freemodel.in/v1",
            model="operator-selected-model",
            api_key_env="FREEMODEL_API_KEY",
        ),
        transport=httpx.MockTransport(handler),
    )
    result = _run(provider.propose("inspect demo health", _evidence()))
    assert result == _proposal()
    assert captured["url"] == "https://freemodel.in/v1/chat/completions"
    assert captured["headers"]["authorization"] == f"Bearer {token}"
    assert captured["body"]["response_format"]["type"] == "json_schema"
    serialized_messages = json.dumps(captured["body"]["messages"])
    assert "inspect demo health" in serialized_messages
    assert token not in serialized_messages
    assert "tools" not in captured["body"]


def test_ollama_uses_native_chat_schema_without_tools() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps(_proposal())}},
        )

    provider = OllamaProposer(
        ProviderConfig("local", "ollama", "http://ollama:11434", "model", None),
        transport=httpx.MockTransport(handler),
    )
    result = _run(provider.propose("inspect", _evidence()))
    assert result == _proposal()
    assert captured["url"] == "http://ollama:11434/api/chat"
    assert captured["body"]["stream"] is False
    assert captured["body"]["format"]["type"] == "object"
    assert "tools" not in captured["body"]


def test_openai_missing_key_is_a_fixed_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_value = "TEST-ONLY-FAKE-KEY"
    monkeypatch.delenv("FREEMODEL_API_KEY", raising=False)
    provider = OpenAICompatProposer(
        ProviderConfig("fm", "openai_compat", "https://provider.example/v1", "m", "FREEMODEL_API_KEY")
    )
    with pytest.raises(ProviderFailure) as exc_info:
        _run(provider.propose("inspect", _evidence()))
    assert exc_info.value.reason_code == "KEY_MISSING"
    assert fake_value not in str(exc_info.value)


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [(429, "RATE_LIMITED"), (500, "PROVIDER_UNAVAILABLE"), (302, "PROVIDER_UNAVAILABLE")],
)
def test_provider_http_statuses_are_sanitized(status_code: int, expected: str) -> None:
    marker = "RESPONSE-BODY-MARKER"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=marker, headers={"location": "https://private.invalid"})

    provider = OpenAICompatProposer(
        ProviderConfig("fm", "openai_compat", "https://provider.example/v1", "m", "PROPOSER_TEST_KEY"),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderFailure) as exc_info:
        _run(provider.propose("inspect", _evidence()))
    assert exc_info.value.reason_code == expected
    assert marker not in str(exc_info.value)
    assert "provider.example" not in str(exc_info.value)


def test_provider_timeout_has_no_transport_details() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=_openai_response())

    provider = OpenAICompatProposer(
        ProviderConfig("fm", "openai_compat", "https://provider.example/v1", "m", "PROPOSER_TEST_KEY"),
        timeout_seconds=0.001,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderFailure) as exc_info:
        _run(provider.propose("inspect", _evidence()))
    assert exc_info.value.reason_code == "TIMEOUT"


def test_provider_connection_refusal_and_malformed_response_are_fixed_codes() -> None:
    def failed(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("fake private endpoint and secret marker")

    provider = OpenAICompatProposer(
        ProviderConfig("fm", "openai_compat", "https://provider.example/v1", "m", "PROPOSER_TEST_KEY"),
        transport=httpx.MockTransport(failed),
    )
    with pytest.raises(ProviderFailure) as exc_info:
        _run(provider.propose("inspect", _evidence()))
    assert exc_info.value.reason_code == "PROVIDER_UNAVAILABLE"
    assert "private endpoint" not in str(exc_info.value)

    malformed = OpenAICompatProposer(
        ProviderConfig("fm", "openai_compat", "https://provider.example/v1", "m", "PROPOSER_TEST_KEY"),
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"unexpected": "shape"})),
    )
    with pytest.raises(InvalidModelOutput):
        _run(malformed.propose("inspect", _evidence()))


def test_provider_response_body_size_is_bounded() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * (64 * 1024 + 1))

    provider = OpenAICompatProposer(
        ProviderConfig("fm", "openai_compat", "https://provider.example/v1", "m", "PROPOSER_TEST_KEY"),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(InvalidModelOutput):
        _run(provider.propose("inspect", _evidence()))


def test_rules_proposer_uses_only_bounded_demo_heuristics() -> None:
    proposer = RulesProposer()
    scale = _run(
        proposer.propose(
            "objective text cannot change the rule",
            EvidenceSummary(desired=4, ready=1, available=1),
        )
    )
    assert scale["proposed_action"] == "scale_deployment"
    assert scale["replicas"] == 3

    restart = _run(
        proposer.propose(
            "irrelevant",
            EvidenceSummary(
                desired=2,
                ready=2,
                available=2,
                pods=[{"phase": "Running", "restart_count": 3}],
            ),
        )
    )
    assert restart["proposed_action"] == "restart_deployment"
    assert restart["replicas"] is None

    pending = _run(
        proposer.propose(
            "irrelevant",
            EvidenceSummary(
                desired=2,
                ready=2,
                available=2,
                pods=[{"phase": "Pending", "restart_count": 0}],
            ),
        )
    )
    assert pending["proposed_action"] == "restart_deployment"
    complete = _run(
        proposer.propose(
            "irrelevant",
            EvidenceSummary(
                desired=2,
                ready=2,
                available=2,
                pods=[{"phase": "Succeeded", "restart_count": 0}],
            ),
        )
    )
    assert complete["proposed_action"] == "none"


def test_invalid_provider_configuration_is_rejected_at_startup_without_echo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    raw = json.dumps(
        [
            {
                "id": "bad-provider",
                "kind": "ollama",
                "base_url": "http://user:FAKE-CONFIG-MARKER@remote.invalid",
                "model": "model",
            }
        ]
    )
    monkeypatch.setenv("AGENT_PROVIDERS_JSON", raw)
    client = TestClient(app)
    with pytest.raises(ProviderConfigurationError) as exc_info:
        client.__enter__()
    assert "FAKE-CONFIG-MARKER" not in str(exc_info.value)
    assert "remote.invalid" not in str(exc_info.value)


@pytest.mark.parametrize(
    ("provider_id", "kind", "base_url", "model", "key_env", "expected_url"),
    [
        (
            "freemodel-main",
            "openai_compat",
            "https://freemodel.in/v1",
            "deepseek-v4.1-flash-1017",
            "FREEMODEL_API_KEY",
            "https://freemodel.in/v1/chat/completions",
        ),
        (
            "groq-main",
            "openai_compat",
            "https://api.groq.com/openai/v1",
            "openai/gpt-oss-20b",
            "GROQ_API_KEY",
            "https://api.groq.com/openai/v1/chat/completions",
        ),
        (
            "gemini-main",
            "openai_compat",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
            "gemini-4-hydrogen",
            "GEMINI_API_KEY",
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        ),
    ],
)
def test_hosted_provider_configs_keep_strict_schema_and_auth_in_transport_only(
    monkeypatch: pytest.MonkeyPatch,
    provider_id: str,
    kind: str,
    base_url: str,
    model: str,
    key_env: str,
    expected_url: str,
) -> None:
    captured: dict = {}
    fake_key = f"TEST-ONLY-KEY-{provider_id}"
    monkeypatch.setenv(key_env, fake_key)
    config = load_provider_configs(
        json.dumps(
            [{
                "id": provider_id,
                "kind": kind,
                "base_url": base_url,
                "model": model,
                "api_key_env": key_env,
            }]
        )
    )[0]

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_openai_response())

    provider = create_proposer(config, transport=httpx.MockTransport(handler))
    raw = _run(provider.propose("inspect demo workload", _evidence()))
    assert raw == _proposal()
    assert captured["url"] == expected_url
    assert captured["authorization"] == f"Bearer {fake_key}"
    request_body = captured["body"]
    assert request_body["model"] == model
    assert request_body["response_format"]["type"] == "json_schema"
    schema = request_body["response_format"]["json_schema"]["schema"]
    assert request_body["response_format"]["json_schema"]["strict"] is True
    assert schema["properties"]["observation"]["maxLength"] == 400
    assert schema["properties"]["explanation"]["maxLength"] == 400
    assert all(fake_key not in message["content"] for message in request_body["messages"])
    assert "tools" not in request_body


def test_env_example_declares_only_the_three_hosted_models_and_secret_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "FREEMODEL_API_KEY",
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "DEEPSEEK_API_KEY",
        "KIMI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    env_example = Path(__file__).resolve().parent.parent / "infra" / ".env.example"
    raw_value = next(
        line.split("=", 1)[1].strip()
        for line in env_example.read_text(encoding="utf-8").splitlines()
        if line.startswith("AGENT_PROVIDERS_JSON=")
    )
    if raw_value.startswith("'") and raw_value.endswith("'"):
        raw_value = raw_value[1:-1]
    providers = load_provider_configs(raw_value)

    assert [provider.id for provider in providers] == [
        "freemodel-main", "groq-main", "gemini-main",
    ]
    assert [provider.kind for provider in providers] == [
        "openai_compat", "openai_compat", "openai_compat",
    ]
    assert [provider.api_key_env for provider in providers] == [
        "FREEMODEL_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY",
    ]
    assert [provider.model for provider in providers] == [
        "deepseek-v4.1-flash-1017", "openai/gpt-oss-20b", "gemini-4-hydrogen",
    ]
    assert all(not provider.key_configured for provider in providers)


def test_deepseek_openai_compat_is_mocked_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "TEST-ONLY-FAKE-KEY"
    monkeypatch.setenv("DEEPSEEK_API_KEY", token)
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_openai_response())

    provider = OpenAICompatProposer(
        ProviderConfig(
            id="deepseek-main",
            kind="openai_compat",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
            api_key_env="DEEPSEEK_API_KEY",
        ),
        transport=httpx.MockTransport(handler),
    )
    result = _run(provider.propose("inspect", _evidence()))
    assert result == _proposal()
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["authorization"] == f"Bearer {token}"
    assert token not in json.dumps(captured["body"]["messages"])
    assert "tools" not in captured["body"]


def test_kimi_openai_compat_is_mocked_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "TEST-ONLY-FAKE-KEY"
    monkeypatch.setenv("KIMI_API_KEY", token)
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_openai_response())

    provider = OpenAICompatProposer(
        ProviderConfig(
            id="kimi-main",
            kind="openai_compat",
            base_url="https://api.moonshot.ai/v1",
            model="kimi-k2-0905-preview",
            api_key_env="KIMI_API_KEY",
        ),
        transport=httpx.MockTransport(handler),
    )
    result = _run(provider.propose("inspect", _evidence()))
    assert result == _proposal()
    assert captured["url"] == "https://api.moonshot.ai/v1/chat/completions"
    assert captured["authorization"] == f"Bearer {token}"
    assert token not in json.dumps(captured["body"]["messages"])
    assert "tools" not in captured["body"]


def test_builtin_providers_are_skipped_when_keys_are_missing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("AGENT_PROVIDERS_JSON", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("KIMI_API_KEY", raising=False)
    with caplog.at_level("INFO", logger="app.services.proposers.config"):
        providers = load_provider_configs()
    assert providers == ()
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "Skipping advisory provider deepseek-main: DEEPSEEK_API_KEY is not set" in messages
    assert "Skipping advisory provider kimi-main: KIMI_API_KEY is not set" in messages
    assert "sk-" not in messages
