"""Cluster read-through endpoint querying the Gateway MCP server."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.schemas.v1.errors import ErrorCode, ErrorDetail, ErrorResponse

DEFAULT_GATEWAY_URL = "http://127.0.0.1:9000/mcp"
CACHE_TTL_SECONDS = 2.0

router = APIRouter(prefix="/cluster", tags=["Cluster"])

# Simple in-memory TTL cache keyed by gateway_url: (expires_at_monotonic, payload)
_deployment_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def get_gateway_url() -> str:
    """Resolve the Gateway MCP URL from GATEWAY_URL or default."""
    raw = os.environ.get("GATEWAY_URL", "").strip()
    return raw or DEFAULT_GATEWAY_URL


async def fetch_gateway_deployment(gateway_url: str) -> dict[str, Any]:
    """Call get_deployment(namespace='demo', name='demo-app') on the Gateway MCP."""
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


@router.get(
    "/deployment",
    status_code=status.HTTP_200_OK,
    summary="Read demo/demo-app deployment status via Gateway MCP",
    responses={
        502: {"model": ErrorResponse, "description": "Gateway MCP unreachable"},
    },
)
async def get_cluster_deployment() -> JSONResponse:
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
        err = ErrorResponse(
            error=ErrorDetail(
                code=ErrorCode.EXECUTION_FAILED,
                message=f"Gateway MCP unreachable: {exc}",
                details={"gateway_url": gateway_url},
            ),
            timestamp=datetime.now(timezone.utc),
        )
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=err.model_dump(mode="json"),
        )

    _deployment_cache[gateway_url] = (time.monotonic() + CACHE_TTL_SECONDS, payload)
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload)
