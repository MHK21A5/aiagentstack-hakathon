"""Server-only, fail-closed configuration for advisory proposal providers."""

from __future__ import annotations

import json
import logging
import math
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


class ProviderConfigurationError(ValueError):
    """Safe configuration error that never includes supplied values."""


@dataclass(frozen=True)
class ProviderConfig:
    id: str
    kind: str
    base_url: str | None
    model: str
    api_key_env: str | None

    @property
    def key_configured(self) -> bool:
        return bool(self.api_key_env and os.environ.get(self.api_key_env))


@dataclass(frozen=True)
class ProposerSettings:
    providers: tuple[ProviderConfig, ...]
    timeout_seconds: float
    include_rules: bool


_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ENV_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
_COMPOSE_HOST_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_ALLOWED_KINDS = frozenset({"rules", "ollama", "openai_compat"})
_ALLOWED_FIELDS = frozenset({"id", "kind", "base_url", "model", "api_key_env"})
_DEEPSEEK_DEFAULT_BASE_URL = "https://api.deepseek.com"
_DEEPSEEK_DEFAULT_MODEL = "deepseek-chat"
_KIMI_DEFAULT_BASE_URL = "https://api.moonshot.ai/v1"
_KIMI_DEFAULT_MODEL = "kimi-k2-0905-preview"
_OLLAMA_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})


def _validate_base_url(kind: str, raw_url: object) -> str:
    if not isinstance(raw_url, str) or not raw_url or len(raw_url) > 2048:
        raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
    try:
        parsed = urlsplit(raw_url)
        # Accessing port can itself raise for malformed port syntax.
        _ = parsed.port
    except ValueError:
        raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration") from None
    if (
        parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not parsed.hostname
    ):
        raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
    if kind == "openai_compat":
        valid_scheme = parsed.scheme == "https"
    else:
        hostname = parsed.hostname.lower()
        valid_scheme = parsed.scheme == "https" or (
            parsed.scheme == "http"
            and (
                hostname in _OLLAMA_LOCAL_HOSTS
                or bool(_COMPOSE_HOST_PATTERN.fullmatch(hostname))
            )
        )
    if not valid_scheme:
        raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
    return raw_url.rstrip("/")


def _optional_openai_compat_from_env(
    *,
    provider_id: str,
    key_env: str,
    base_env: str,
    model_env: str,
    default_base_url: str,
    default_model: str,
) -> ProviderConfig | None:
    """Register an OpenAI-compatible provider from env vars; skip if the key is unset."""
    if not os.environ.get(key_env, "").strip():
        logger.info(
            "Skipping advisory provider %s: %s is not set",
            provider_id,
            key_env,
        )
        return None
    base_url = os.environ.get(base_env, "").strip() or default_base_url
    model = os.environ.get(model_env, "").strip() or default_model
    return ProviderConfig(
        provider_id,
        "openai_compat",
        _validate_base_url("openai_compat", base_url),
        model,
        key_env,
    )


def _builtin_env_providers(existing_ids: set[str]) -> tuple[ProviderConfig, ...]:
    extras: list[ProviderConfig] = []
    candidates = (
        _optional_openai_compat_from_env(
            provider_id="deepseek-main",
            key_env="DEEPSEEK_API_KEY",
            base_env="DEEPSEEK_BASE_URL",
            model_env="DEEPSEEK_MODEL",
            default_base_url=_DEEPSEEK_DEFAULT_BASE_URL,
            default_model=_DEEPSEEK_DEFAULT_MODEL,
        ),
        _optional_openai_compat_from_env(
            provider_id="kimi-main",
            key_env="KIMI_API_KEY",
            base_env="KIMI_BASE_URL",
            model_env="KIMI_MODEL",
            default_base_url=_KIMI_DEFAULT_BASE_URL,
            default_model=_KIMI_DEFAULT_MODEL,
        ),
    )
    for provider in candidates:
        if provider is None:
            continue
        if provider.id in existing_ids:
            raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
        extras.append(provider)
        existing_ids.add(provider.id)
    return tuple(extras)


def load_provider_configs(raw: str | None = None) -> tuple[ProviderConfig, ...]:
    """Parse and validate configured providers without exposing malformed values."""
    source = os.environ.get("AGENT_PROVIDERS_JSON", "") if raw is None else raw
    if not source.strip():
        if raw is None:
            return _builtin_env_providers(set())
        return ()
    try:
        document = json.loads(source)
    except (TypeError, json.JSONDecodeError):
        raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration") from None
    if not isinstance(document, list) or len(document) > 32:
        raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")

    providers: list[ProviderConfig] = []
    seen_ids: set[str] = set()
    for item in document:
        if not isinstance(item, dict) or set(item) - _ALLOWED_FIELDS:
            raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
        provider_id = item.get("id")
        kind = item.get("kind")
        model = item.get("model")
        key_env = item.get("api_key_env")
        if (
            not isinstance(provider_id, str)
            or not _ID_PATTERN.fullmatch(provider_id)
            or provider_id in seen_ids
            or not isinstance(kind, str)
            or kind not in _ALLOWED_KINDS
        ):
            raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
        seen_ids.add(provider_id)

        if kind == "rules":
            if item.get("base_url") not in (None, "") or key_env not in (None, ""):
                raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
            if model is not None and (not isinstance(model, str) or not model or len(model) > 128):
                raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
            providers.append(ProviderConfig(provider_id, kind, None, model or "rules-v1", None))
            continue

        if not isinstance(model, str) or not model.strip() or len(model) > 128:
            raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
        base_url = _validate_base_url(kind, item.get("base_url"))
        if key_env is not None and (
            not isinstance(key_env, str) or not _ENV_PATTERN.fullmatch(key_env)
        ):
            raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
        if kind == "openai_compat" and not key_env:
            raise ProviderConfigurationError("Invalid AGENT_PROVIDERS_JSON configuration")
        providers.append(
            ProviderConfig(provider_id, kind, base_url, model.strip(), key_env or None)
        )
    if raw is None:
        providers.extend(_builtin_env_providers(seen_ids))
    return tuple(providers)


def load_proposer_settings() -> ProposerSettings:
    """Read and validate provider runtime settings at application startup."""
    timeout_raw = os.environ.get("AGENT_TIMEOUT_SECONDS", "20")
    try:
        timeout = float(timeout_raw)
    except (TypeError, ValueError):
        raise ProviderConfigurationError("Invalid AGENT_TIMEOUT_SECONDS configuration") from None
    if not math.isfinite(timeout) or not 0.1 <= timeout <= 120:
        raise ProviderConfigurationError("Invalid AGENT_TIMEOUT_SECONDS configuration")

    rules_raw = os.environ.get("AGENT_COUNCIL_INCLUDE_RULES", "true").strip().lower()
    if rules_raw not in {"true", "false"}:
        raise ProviderConfigurationError("Invalid AGENT_COUNCIL_INCLUDE_RULES configuration")
    return ProposerSettings(
        providers=load_provider_configs(),
        timeout_seconds=timeout,
        include_rules=rules_raw == "true",
    )
