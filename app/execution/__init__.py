"""Isolated execution adapter package for AgentShield."""

from app.execution.base import (
    ExecutionAdapter,
    ExecutionAdapterResult,
    ExecutionTimeoutError,
    SandboxUnavailableError,
)
from app.execution.factory import create_execution_adapter
from app.execution.kubernetes_adapter import KubernetesSandboxAdapter
from app.execution.sandbox import LocalMockSandboxAdapter

__all__ = [
    "ExecutionAdapter",
    "ExecutionAdapterResult",
    "ExecutionTimeoutError",
    "KubernetesSandboxAdapter",
    "LocalMockSandboxAdapter",
    "SandboxUnavailableError",
    "create_execution_adapter",
]
