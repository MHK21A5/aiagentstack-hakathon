"""Cluster read-through endpoint querying the Gateway MCP server."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx

from app.api.deps import (
    AuthorizationDeniedError,
    get_contract_database,
    get_current_user,
    record_authorization_denied,
)
from app.core.target import TARGET_DEPLOYMENT, TARGET_NAMESPACE
from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.executions import ExecutionStatus
from app.services.audit_service import AuditService
from app.services.monitor_authority import MonitorAuthorityService

DEFAULT_GATEWAY_EXECUTE_URL = "http://gateway:9001"
CACHE_TTL_SECONDS = 4.0
ALLOWED_CLUSTER_ROLES: tuple[UserRole, ...] = (
    UserRole.ADMIN,
    UserRole.APPROVER,
    UserRole.AUDITOR,
)

_BEARER_SCHEME = HTTPBearer(auto_error=False)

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
        "namespace": TARGET_NAMESPACE,
        "deployment": TARGET_DEPLOYMENT,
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
                    "arguments": {"namespace": TARGET_NAMESPACE, "name": TARGET_DEPLOYMENT},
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
    if (
        payload.get("namespace") != TARGET_NAMESPACE
        or payload.get("deployment") != TARGET_DEPLOYMENT
    ):
        return _denied("SCOPE_MISMATCH")
    pods = payload.get("pods")
    if not isinstance(pods, list):
        return _denied("INVALID_GATEWAY_RESULT")

    return {
        "decision": "ALLOW",
        "reason_code": "AUTHORITY_CLAIMED",
        "namespace": TARGET_NAMESPACE,
        "deployment": TARGET_DEPLOYMENT,
        "desired_replicas": payload.get("desired_replicas"),
        "ready_replicas": payload.get("ready_replicas"),
        "available_replicas": payload.get("available_replicas"),
        "image": payload.get("image"),
        "rollout_complete": payload.get("rollout_complete"),
        "pods": pods,
    }


def _require_cluster_access(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
    database: ContractDatabase = Depends(get_contract_database),
) -> UserResponse:
    """Enforce single JWT auth and RBAC while auditing unauthorized attempts."""
    try:
        current_user = get_current_user(credentials=credentials, database=database)
    except HTTPException:
        audit_service = AuditService(database=database)
        entry = audit_service.build_event(
            event_type=AuditEventType.AUTHORIZATION_DENIED,
            agent_id="unauthenticated",
            requested_by="unauthenticated",
            contract_id=None,
            contract_version=None,
            action_name=None,
            decision=None,
            contract_status=None,
            reason=f"Unauthenticated or invalid token access attempt to {request.method} {request.url.path}.",
            metadata={"resource": f"{request.method} {request.url.path}", "status_code": 401},
        )
        audit_service.record_event(entry)
        raise

    if current_user.role not in ALLOWED_CLUSTER_ROLES:
        reason = (
            f"Role '{current_user.role.value}' is not authorized to access "
            f"{request.method} {request.url.path}."
        )
        record_authorization_denied(
            database=database,
            user=current_user,
            reason=reason,
            resource=f"{request.method} {request.url.path}",
        )
        raise AuthorizationDeniedError(reason)

    return current_user


@router.get(
    "/deployment",
    status_code=status.HTTP_200_OK,
    summary="Read demo/demo-app deployment status through the private Gateway API",
)
async def get_cluster_deployment(
    database: ContractDatabase = Depends(get_contract_database),
    current_user: UserResponse = Depends(_require_cluster_access),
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
        try:
            payload = await fetch_gateway_deployment(
                get_gateway_execute_url(),
                os.environ.get("GATEWAY_SHARED_SECRET", ""),
                str(contract_id),
            )
        except Exception:
            payload = _denied("GATEWAY_UNAVAILABLE")
        if payload.get("decision") == "BLOCK":
            audit_user = current_user if isinstance(current_user, UserResponse) else None
            audit_service = AuditService(database=database)
            failure_entry = audit_service.build_event(
                event_type=AuditEventType.EXECUTION_FAILED,
                agent_id=(audit_user.agent_id or audit_user.username) if audit_user else "system:monitor",
                requested_by=audit_user.username if audit_user else "system:monitor",
                contract_id=contract_id,
                contract_version=None,
                action_name="get_deployments",
                decision=None,
                contract_status=None,
                execution_status=ExecutionStatus.FAILED,
                reason="Gateway denied or could not complete the monitor read.",
                metadata={
                    "resource": "GET /api/v1/cluster/deployment",
                    "reason_code": str(payload.get("reason_code", "GATEWAY_DENIED")),
                },
            )
            audit_service.record_event(failure_entry)
        cached_at = time.monotonic()
        _deployment_cache[cache_key] = (cached_at + CACHE_TTL_SECONDS, payload)
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload)


async def read_monitor_status_payload(
    database: ContractDatabase,
    current_user: UserResponse,
) -> dict[str, Any]:
    """Reuse the authenticated cluster route's exact monitor/cache/gateway read path."""
    response = await get_cluster_deployment(database=database, current_user=current_user)
    try:
        payload = json.loads(response.body)
    except (TypeError, ValueError):
        return _denied("INVALID_GATEWAY_RESULT")
    return payload if isinstance(payload, dict) else _denied("INVALID_GATEWAY_RESULT")
