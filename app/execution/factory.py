"""Authoritative execution adapter factory for AgentShield."""

from __future__ import annotations

import os

from app.execution.base import ExecutionAdapter
from app.execution.gateway_client import GatewayExecutionAdapter
from app.execution.kubernetes_adapter import KubernetesSandboxAdapter
from app.execution.sandbox import LocalMockSandboxAdapter


def create_execution_adapter(mode: str | None = None) -> ExecutionAdapter:
    """Resolve and construct the configured ExecutionAdapter without silent fallback.

    Supported modes (from explicit ``mode`` or ``AGENTSHIELD_EXECUTOR``):
    - ``mock`` (default): ``LocalMockSandboxAdapter``
    - ``kubernetes``: ``KubernetesSandboxAdapter.from_env()`` (fails closed if unavailable)
    - ``gateway``: ``GatewayExecutionAdapter.from_env()``
    """
    selected = (
        mode if mode is not None else os.environ.get("AGENTSHIELD_EXECUTOR", "mock")
    ).strip().lower()

    if selected == "mock":
        return LocalMockSandboxAdapter()
    if selected == "kubernetes":
        return KubernetesSandboxAdapter.from_env()
    if selected == "gateway":
        return GatewayExecutionAdapter.from_env()

    raise RuntimeError(f"Execution adapter configuration is invalid: '{selected}'.")
