"""Abstract isolated execution adapter interfaces and domain exceptions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from app.schemas.v1.contracts import ContractResponse
from app.schemas.v1.errors import ErrorDetail
from app.schemas.v1.executions import ExecutionStatus


class SandboxUnavailableError(Exception):
    """Raised when the isolated execution environment is unavailable."""


class ExecutionTimeoutError(Exception):
    """Raised when an isolated execution exceeds its timeout."""


@dataclass(frozen=True)
class ExecutionAdapterResult:
    """Structured outcome returned by an isolated execution adapter."""

    status: ExecutionStatus
    result: dict[str, Any] | None = None
    error: ErrorDetail | None = None


class ExecutionAdapter(Protocol):
    """Controlled interface between AgentShield and an isolated execution runtime."""

    def execute(
        self,
        contract: ContractResponse,
        *,
        execution_id: UUID,
        timeout_seconds: float = 30.0,
    ) -> ExecutionAdapterResult:
        """Execute an authorized contract action inside an isolated environment."""
        ...
