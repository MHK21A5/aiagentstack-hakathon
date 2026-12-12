"""Authoritative execution adapter factory for AgentShield."""

from __future__ import annotations

import os

from app.execution.base import ExecutionAdapter
from app.execution.gateway_client import GatewayExecutionAdapter
from app.execution.sandbox import LocalMockSandboxAdapter


def create_execution_adapter(mode: str | None = None) -> ExecutionAdapter:
    """Resolve and construct the configured ExecutionAdapter without silent fallback.

    Supported modes (from explicit ``mode`` or ``AGENTSHIELD_EXECUTOR``):
    - ``gateway`` (default): ``GatewayExecutionAdapter.from_env()``
    - ``mock``: ``LocalMockSandboxAdapter`` (simulated, for development/tests)
    """
    selected = (
        mode if mode is not None else os.environ.get("AGENTSHIELD_EXECUTOR", "gateway")
    ).strip().lower()

    if selected == "mock":
        return LocalMockSandboxAdapter()
    if selected == "gateway":
        return GatewayExecutionAdapter.from_env()

    raise RuntimeError(f"Execution adapter configuration is invalid: '{selected}'.")
