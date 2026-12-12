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
    def __init__(
        self,
        base_url: str,
        secret: str,
        timeout: float = 90.0,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._secret = secret
        self._timeout = timeout
        self._transport = transport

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
        elif action == "get_deployments":
            tool = "get_deployment"
            arguments = {"namespace": contract.action.namespace, "name": target}
        else:
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(code=ErrorCode.POLICY_BLOCKED,
                                  message="Action is not executable through the gateway."),
            )
        try:
            request_url = f"{self._base_url}/internal/v1/execute"
            request_headers = {"X-Gateway-Secret": self._secret}
            request_json = {
                "contract_id": str(contract.contract_id),
                "tool": tool,
                "arguments": arguments,
            }
            if self._transport is None:
                response = httpx.post(
                    request_url,
                    headers=request_headers,
                    json=request_json,
                    timeout=self._timeout,
                )
            else:
                with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                    response = client.post(request_url, headers=request_headers, json=request_json)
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
        if action == "get_deployments":
            if payload.get("decision") == "ALLOW":
                return ExecutionAdapterResult(
                    status=ExecutionStatus.SUCCEEDED,
                    result={"sandbox_mode": "gateway", "simulated": False, **payload},
                )
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(code=ErrorCode.POLICY_BLOCKED,
                                  message="Gateway refused the execution."),
            )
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
