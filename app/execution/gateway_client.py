"""HTTP adapter for executing approved contracts through the private gateway."""

from __future__ import annotations

import os
from typing import Any
from uuid import UUID

import httpx

from app.execution.base import ExecutionAdapterResult, ExecutionTimeoutError
from app.schemas.v1.contracts import ContractResponse
from app.schemas.v1.errors import ErrorCode, ErrorDetail
from app.schemas.v1.executions import ExecutionStatus


class GatewayExecutionAdapter:
    def __init__(self, base_url: str, secret: str, timeout: float = 90.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._secret = secret
        self._timeout = timeout

    @classmethod
    def from_env(cls) -> "GatewayExecutionAdapter":
        base_url = os.environ.get("GATEWAY_INTERNAL_URL", "").strip()
        secret = os.environ.get("GATEWAY_SHARED_SECRET", "")
        if not base_url or not secret:
            raise RuntimeError("Gateway execution configuration is incomplete")
        return cls(base_url, secret)

    def execute(self, contract: ContractResponse, *, execution_id: UUID,
                timeout_seconds: float = 90.0) -> ExecutionAdapterResult:
        del execution_id
        action = contract.action.action
        target = contract.action.target.removeprefix("deployment/")
        if action == "scale_deployment":
            tool = action
            arguments = {"namespace": contract.action.namespace, "name": target,
                         "replicas": contract.action.parameters.get("replicas")}
        elif action == "restart_deployment":
            tool = action
            arguments = {"namespace": contract.action.namespace, "name": target}
        else:
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(code=ErrorCode.POLICY_BLOCKED,
                                  message="Action is not executable through the gateway."),
            )
        try:
            response = httpx.post(
                f"{self._base_url}/internal/v1/execute",
                headers={"X-Gateway-Secret": self._secret},
                json={"contract_id": str(contract.contract_id), "tool": tool,
                      "arguments": arguments},
                timeout=self._timeout,
            )
        except httpx.TimeoutException:
            raise ExecutionTimeoutError("Gateway execution outcome is unknown.") from None
        except httpx.HTTPError:
            raise ExecutionTimeoutError("Gateway execution outcome is unknown.") from None
        try:
            payload: Any = response.json()
        except Exception:
            raise RuntimeError("Gateway returned an invalid response.") from None
        if response.status_code != 200 or not isinstance(payload, dict):
            raise RuntimeError("Gateway execution request failed.")
        status = payload.get("status")
        if status == "complete":
            return ExecutionAdapterResult(
                status=ExecutionStatus.SUCCEEDED,
                result={"sandbox_mode": "gateway", "simulated": False,
                        **(payload.get("rollout") or {})},
            )
        if status in {"timeout", "progressing", "outcome_unknown"}:
            return ExecutionAdapterResult(
                status=ExecutionStatus.UNKNOWN if status == "outcome_unknown" else ExecutionStatus.FAILED,
                error=ErrorDetail(code=ErrorCode.EXECUTION_FAILED,
                                  message="Gateway rollout did not complete."),
            )
        return ExecutionAdapterResult(
            status=ExecutionStatus.BLOCKED,
            error=ErrorDetail(code=ErrorCode.POLICY_BLOCKED,
                              message="Gateway refused the execution."),
        )
