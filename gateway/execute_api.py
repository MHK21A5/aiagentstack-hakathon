"""Secret-authenticated private execution API, separate from agent MCP tools."""

from __future__ import annotations

import hmac
import os
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from gateway.authority_http import HttpAuthorityProvider
from gateway.boundary import Blocked, DispatchOutcomeUnknown, Gateway
from gateway.k8s_reads import KubernetesReadAdapter
from gateway.k8s_writes import KubernetesWriteAdapter


class ExecuteRequest(BaseModel):
    # UUIDs arrive as JSON strings; Gateway write models enforce strict
    # argument validation after this transport envelope is parsed.
    model_config = ConfigDict(extra="forbid")
    contract_id: UUID
    tool: str
    arguments: dict[str, Any]


class _GatewayAdapter:
    """Keep all Kubernetes client access inside gateway/ for reads and writes."""

    def __init__(self) -> None:
        self.reader = KubernetesReadAdapter.from_env()
        self.writer = KubernetesWriteAdapter.from_env()

    def get_deployment(self, arguments):
        return self.reader.get_deployment(arguments)

    def read_logs(self, arguments):
        return self.reader.read_logs(arguments)

    def scale(self, namespace: str, name: str, replicas: int):
        return self.writer.scale(namespace, name, replicas)

    def restart(self, namespace: str, name: str):
        return self.writer.restart(namespace, name)


def create_execute_app() -> FastAPI:
    secret = os.environ.get("GATEWAY_SHARED_SECRET", "")
    if not secret:
        raise RuntimeError("Gateway shared secret is required")
    backend_url = os.environ.get("AGENTSHIELD_BACKEND_URL", "").strip()
    if not backend_url:
        raise RuntimeError("Backend authority URL is required")
    adapter = _GatewayAdapter()
    application = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @application.post("/internal/v1/execute")
    def execute(payload: ExecuteRequest,
                x_gateway_secret: str | None = Header(default=None, alias="X-Gateway-Secret")):
        if not x_gateway_secret or not hmac.compare_digest(x_gateway_secret, secret):
            raise HTTPException(status_code=401, detail={"reason_code": "UNAUTHORIZED"})
        gateway = Gateway(
            HttpAuthorityProvider(backend_url, secret, str(payload.contract_id)),
            adapter,
            action_id_factory=lambda: f"gateway-{uuid4()}",
        )
        try:
            result = gateway.execute(None, payload.tool, payload.arguments)
            return result
        except Blocked as error:
            return {"status": "blocked", "reason_code": error.reason_code}
        except DispatchOutcomeUnknown:
            return {"status": "outcome_unknown", "reason_code": "OUTCOME_UNKNOWN"}

    return application
