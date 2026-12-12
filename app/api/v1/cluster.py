"""Cluster read-through endpoint querying the Gateway MCP server."""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
import httpx

from app.api.deps import get_contract_database, require_roles
from app.db.database import ContractDatabase
from app.schemas.v1.auth import UserResponse, UserRole
from app.services.monitor_authority import MonitorAuthorityService

DEFAULT_GATEWAY_EXECUTE_URL = "http://gateway:9001"
CACHE_TTL_SECONDS = 4.0

router = APIRouter(prefix="/cluster", tags=["Cluster"])

# Cache is scoped to the monitor contract ID. Denials are cached briefly too.
_deployment_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_deployment_cache_lock = asyncio.Lock()


def get_gateway_execute_url() -> str:
    """Resolve the private gateway execute URL; never use the MCP contract ID."""
    return os.environ.get("GATEWAY_INTERNAL_URL", "").strip() or DEFAULT_GATEWAY_EXECUTE_URL


def build_execute_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/internal/v1/execute"


def _denied(reason_code: str) -> dict[str, Any]:
    return {
        "decision": "BLOCK",
        "reason_code": reason_code,
        "namespace": "demo",
        "deployment": "demo-app",
        "desired_replicas": None,
        "ready_replicas": None,
        "available_replicas": None,
        "image": None,
        "rollout_complete": False,
        "pods": [],
    }


async def fetch_gateway_deployment(
    gateway_url: str,
    secret: str,
    contract_id: str,
) -> dict[str, Any]:
    """Execute one authority-checked read through the gateway's private API."""
    if not gateway_url or not secret:
        return _denied("GATEWAY_UNCONFIGURED")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                build_execute_url(gateway_url),
                headers={"X-Gateway-Secret": secret},
                json={
                    "contract_id": contract_id,
                    "tool": "get_deployment",
                    "arguments": {"namespace": "demo", "name": "demo-app"},
                },
            )
            if response.status_code != 200:
                return _denied("GATEWAY_DENIED")
            payload = response.json()
    except Exception:
        return _denied("GATEWAY_UNAVAILABLE")

    if not isinstance(payload, dict) or payload.get("simulated") is True:
        return _denied("INVALID_GATEWAY_RESULT")
    if payload.get("status") == "blocked" or payload.get("decision") != "ALLOW":
        return _denied("GATEWAY_DENIED")
    if payload.get("namespace") != "demo" or payload.get("deployment") != "demo-app":
        return _denied("SCOPE_MISMATCH")
    pods = payload.get("pods")
    if not isinstance(pods, list):
        return _denied("INVALID_GATEWAY_RESULT")

    return {
        "decision": "ALLOW",
        "reason_code": "AUTHORITY_CLAIMED",
        "namespace": "demo",
        "deployment": "demo-app",
        "desired_replicas": payload.get("desired_replicas"),
        "ready_replicas": payload.get("ready_replicas"),
        "available_replicas": payload.get("available_replicas"),
        "image": payload.get("image"),
        "rollout_complete": payload.get("rollout_complete"),
        "pods": pods,
    }


@router.get(
    "/deployment",
    status_code=status.HTTP_200_OK,
    summary="Read demo/demo-app deployment status through the private Gateway API",
)
async def get_cluster_deployment(
    database: ContractDatabase = Depends(get_contract_database),
    _user: UserResponse = Depends(
        require_roles(UserRole.AGENT, UserRole.APPROVER, UserRole.ADMIN, UserRole.AUDITOR)
    ),
) -> JSONResponse:
    """Read via a short-lived monitor contract and coalesce status requests."""
    try:
        contract_id = await asyncio.to_thread(
            MonitorAuthorityService(database).get_monitor_contract_id
        )
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=_denied("MONITOR_AUTHORITY_UNAVAILABLE"),
        )

    cache_key = str(contract_id)
    now = time.monotonic()
    cached = _deployment_cache.get(cache_key)
    if cached is not None and now < cached[0]:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=cached[1],
        )

    async with _deployment_cache_lock:
        now = time.monotonic()
        cached = _deployment_cache.get(cache_key)
        if cached is not None and now < cached[0]:
            return JSONResponse(status_code=status.HTTP_200_OK, content=cached[1])
        payload = await fetch_gateway_deployment(
            get_gateway_execute_url(),
            os.environ.get("GATEWAY_SHARED_SECRET", ""),
            str(contract_id),
        )
        cached_at = time.monotonic()
        _deployment_cache[cache_key] = (cached_at + CACHE_TTL_SECONDS, payload)
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload)
