"""FastAPI application entry point for AgentShield API."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import Field

from app.schemas.v1.common import API_VERSION_V1, BaseContractModel


class RootResponse(BaseContractModel):
    """Service metadata returned by the root endpoint."""

    service: str = Field(
        default="agentshield-api",
        description="Canonical service name.",
    )
    title: str = Field(
        default="AgentShield API",
        description="API title.",
    )
    version: str = Field(
        default="1.0.0",
        description="Application release version.",
    )
    api_version: Literal["v1"] = Field(
        default=API_VERSION_V1,
        description="Active API contract version.",
    )
    health_url: str = Field(
        default="/health",
        description="Primary health check endpoint path.",
    )


class HealthResponse(BaseContractModel):
    """Standard health check payload for liveness/readiness probes."""

    status: Literal["healthy"] = Field(
        default="healthy",
        description="Current health status of the API service.",
    )
    service: Literal["agentshield-api"] = Field(
        default="agentshield-api",
        description="Service identifier.",
    )
    api_version: Literal["v1"] = Field(
        default=API_VERSION_V1,
        description="Active API contract version.",
    )


def _health_payload() -> HealthResponse:
    """Build the shared health response payload."""
    return HealthResponse()


app = FastAPI(
    title="AgentShield API",
    description="Security Gateway for Autonomous AI Agents",
    version="1.0.0",
)

v1_router = APIRouter(prefix="/api/v1", tags=["Health"])


@app.get("/", response_model=RootResponse, tags=["Root"])
def read_root() -> RootResponse:
    """Return basic service metadata for AgentShield API."""
    return RootResponse()


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health_check() -> HealthResponse:
    """Return unversioned service health status."""
    return _health_payload()


@v1_router.get("/health", response_model=HealthResponse)
def health_check_v1() -> HealthResponse:
    """Return v1-prefixed service health status."""
    return _health_payload()


app.include_router(v1_router)
