"""Safe local mock/test sandbox adapter for isolated action execution."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.execution.base import ExecutionAdapterResult, SandboxUnavailableError
from app.schemas.v1.contracts import ContractResponse
from app.schemas.v1.errors import ErrorCode, ErrorDetail
from app.schemas.v1.executions import ExecutionStatus
from app.services.policy import DEFAULT_ALLOWED_ACTIONS


class LocalMockSandboxAdapter:
    """Deterministic local mock adapter simulating isolated Kubernetes MCP execution.

    Never executes shell commands, arbitrary Python, or real cluster mutations.
    """

    def __init__(self, *, available: bool = True) -> None:
        self._available = available

    @property
    def available(self) -> bool:
        """Return whether the mock sandbox runtime is available."""
        return self._available

    def execute(
        self,
        contract: ContractResponse,
        *,
        execution_id: UUID,
        timeout_seconds: float = 30.0,
    ) -> ExecutionAdapterResult:
        """Simulate isolated execution of an allowlisted contract action."""
        if not self._available:
            raise SandboxUnavailableError("Isolated execution sandbox is unavailable.")

        if timeout_seconds <= 0:
            return ExecutionAdapterResult(
                status=ExecutionStatus.FAILED,
                error=ErrorDetail(
                    code=ErrorCode.EXECUTION_FAILED,
                    message="Execution timeout must be positive.",
                ),
            )

        action_name = contract.action.action
        if action_name not in DEFAULT_ALLOWED_ACTIONS:
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(
                    code=ErrorCode.POLICY_BLOCKED,
                    message=f"Action '{action_name}' is not permitted by sandbox allowlist.",
                ),
            )

        output: dict[str, Any] = {
            "execution_id": str(execution_id),
            "action": action_name,
            "target": contract.action.target,
            "namespace": contract.action.namespace,
            "parameters": contract.action.parameters,
            "sandbox_mode": "local_mock",
            "simulated": True,
        }
        return ExecutionAdapterResult(
            status=ExecutionStatus.SUCCEEDED,
            result=output,
            error=None,
        )
