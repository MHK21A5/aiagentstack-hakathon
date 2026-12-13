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

_SAFE_GATEWAY_REASON_CODES = frozenset(
    {
        "ALLOW",
        "APPROVAL_REQUIRED",
        "AUTHORITY_CHANGED",
        "AUTHORITY_CLAIMED",
        "AUTHORITY_DENIED",
        "AUTHORITY_OR_CLAIM_DENIED",
        "AUTHORITY_UNAVAILABLE",
        "ACTION_ALREADY_CLAIMED",
        "ACTION_ID_REUSED",
        "CLAIM_REFUSED",
        "CONTRACT_EXPIRED",
        "CONTRACT_INACTIVE",
        "CONTRACT_NOT_FOUND",
        "CONTRACT_REVOKED",
        "DISPATCHED",
        "GATEWAY_DENIED",
        "GATEWAY_UNAVAILABLE",
        "GATEWAY_UNCONFIGURED",
        "INVALID_ARGUMENTS",
        "OUTCOME_UNKNOWN",
        "SCOPE_MISMATCH",
        "TARGET_BLOCKED",
        "TOOL_UNDELEGATED",
        "UNAUTHORIZED",
    }
)


def _reason_code(payload: dict[str, Any]) -> str:
    candidate = payload.get("reason_code")
    if isinstance(candidate, str) and candidate.upper() in _SAFE_GATEWAY_REASON_CODES:
        return candidate.upper()
    return "GATEWAY_REFUSED"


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
        elif action == "get_pod_logs":
            tool = "read_logs"
            arguments = {
                "namespace": contract.action.namespace,
                "deployment": target,
                "tail_lines": contract.action.parameters.get("tail_lines", 100),
            }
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
        reason_code = _reason_code(payload)
        if action == "get_deployments":
            if payload.get("decision") == "ALLOW":
                return ExecutionAdapterResult(
                    status=ExecutionStatus.SUCCEEDED,
                    result={
                        "sandbox_mode": "gateway",
                        "simulated": False,
                        "reason_code": reason_code,
                        **{
                            key: payload[key]
                            for key in (
                                "namespace", "deployment", "desired_replicas",
                                "ready_replicas", "available_replicas", "image",
                                "rollout_complete", "pods",
                            )
                            if key in payload
                        },
                    },
                )
            return self._blocked_result(reason_code)
        if action == "get_pod_logs":
            if payload.get("decision") == "ALLOW":
                return ExecutionAdapterResult(
                    status=ExecutionStatus.SUCCEEDED,
                    result={
                        "sandbox_mode": "gateway",
                        "simulated": False,
                        "reason_code": reason_code,
                        **{
                            key: payload[key]
                            for key in (
                                "namespace", "deployment", "pod_name", "tail_lines",
                                "log_lines_untrusted_data", "truncated",
                            )
                            if key in payload
                        },
                    },
                )
            return self._blocked_result(reason_code)
        rollout = payload.get("rollout")
        result = {
            "sandbox_mode": "gateway",
            "simulated": False,
            "gateway_status": status,
            "reason_code": reason_code,
            **(rollout if isinstance(rollout, dict) else {}),
        }
        if status == "complete":
            return ExecutionAdapterResult(
                status=ExecutionStatus.SUCCEEDED,
                result=result,
            )
        if status in {"timeout", "progressing", "outcome_unknown"}:
            return ExecutionAdapterResult(
                status=ExecutionStatus.UNKNOWN,
                result=result,
                error=ErrorDetail(code=ErrorCode.EXECUTION_FAILED,
                                  message="Gateway rollout outcome is not complete yet.",
                                  details={"reason_code": reason_code}),
            )
        return self._blocked_result(reason_code, result)

    @staticmethod
    def _blocked_result(
        reason_code: str,
        result: dict[str, Any] | None = None,
    ) -> ExecutionAdapterResult:
        return ExecutionAdapterResult(
            status=ExecutionStatus.BLOCKED,
            result=result or {
                "sandbox_mode": "gateway",
                "simulated": False,
                "reason_code": reason_code,
            },
            error=ErrorDetail(
                code=ErrorCode.POLICY_BLOCKED,
                message="Gateway refused the execution.",
                details={"reason_code": reason_code},
            ),
        )
