"""Cluster read-through endpoint querying the Gateway MCP server."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.api.deps import (
    AuthorizationDeniedError,
    get_contract_database,
    get_current_user,
    record_authorization_denied,
)
from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.errors import ErrorCode, ErrorDetail, ErrorResponse
from app.schemas.v1.executions import ExecutionStatus
from app.services.audit_service import AuditService

logger = logging.getLogger("agentshield.cluster")

DEFAULT_GATEWAY_URL = "http://127.0.0.1:9000/mcp"
CACHE_TTL_SECONDS = 2.0
GATEWAY_TIMEOUT_SECONDS = 5.0
ALLOWED_CLUSTER_ROLES: tuple[UserRole, ...] = (
    UserRole.ADMIN,
    UserRole.APPROVER,
    UserRole.AUDITOR,
)

_BEARER_SCHEME = HTTPBearer(auto_error=False)

router = APIRouter(prefix="/cluster", tags=["Cluster"])

# Simple in-memory TTL cache keyed by gateway_url: (expires_at_monotonic, payload)
_deployment_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def get_gateway_url() -> str:
    """Resolve the Gateway MCP URL from GATEWAY_URL or default."""
    raw = os.environ.get("GATEWAY_URL", "").strip()
    return raw or DEFAULT_GATEWAY_URL


async def fetch_gateway_deployment(gateway_url: str) -> dict[str, Any]:
    """Call get_deployment(namespace='demo', name='demo-app') on the Gateway MCP."""
    async with asyncio.timeout(GATEWAY_TIMEOUT_SECONDS):
        async with streamablehttp_client(gateway_url) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(
                    "get_deployment",
                    {"namespace": "demo", "name": "demo-app"},
                )

    if getattr(result, "structuredContent", None) is not None:
        return dict(result.structuredContent)

    for block in getattr(result, "content", []):
        text = getattr(block, "text", None)
        if text:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed

    raise RuntimeError("Gateway returned an empty or non-JSON response.")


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
    summary="Read demo/demo-app deployment status via Gateway MCP",
    responses={
        401: {"model": ErrorResponse, "description": "Authentication required"},
        403: {"model": ErrorResponse, "description": "Insufficient role permissions"},
        502: {"model": ErrorResponse, "description": "Gateway MCP unreachable"},
    },
)
async def get_cluster_deployment(
    current_user: UserResponse = Depends(_require_cluster_access),
    database: ContractDatabase = Depends(get_contract_database),
) -> JSONResponse:
    """Forward get_deployment(demo/demo-app) to Gateway MCP with a 2s TTL cache."""
    gateway_url = get_gateway_url()
    now = time.monotonic()
    cached = _deployment_cache.get(gateway_url)
    if cached is not None:
        expires_at, cached_payload = cached
        if now < expires_at:
            return JSONResponse(status_code=status.HTTP_200_OK, content=cached_payload)

    try:
        payload = await fetch_gateway_deployment(gateway_url)
    except Exception as exc:
        logger.warning(
            "cluster_deployment_fetch_failed actor=%s error_type=%s",
            current_user.username,
            type(exc).__name__,
        )
        audit_service = AuditService(database=database)
        failure_entry = audit_service.build_event(
            event_type=AuditEventType.EXECUTION_FAILED,
            agent_id=current_user.agent_id or current_user.username,
            requested_by=current_user.username,
            contract_id=None,
            contract_version=None,
            action_name="get_deployments",
            decision=None,
            contract_status=None,
            execution_status=ExecutionStatus.FAILED,
            reason="Cluster gateway is currently unreachable.",
            metadata={
                "resource": "GET /api/v1/cluster/deployment",
                "error_type": type(exc).__name__,
            },
        )
        audit_service.record_event(failure_entry)
        err = ErrorResponse(
            error=ErrorDetail(
                code=ErrorCode.EXECUTION_FAILED,
                message="Cluster gateway is currently unreachable.",
            ),
            timestamp=datetime.now(timezone.utc),
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=err.model_dump(mode="json"),
        )

    _deployment_cache[gateway_url] = (time.monotonic() + CACHE_TTL_SECONDS, payload)
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload)
