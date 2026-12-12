"""FastAPI application entry point for AgentShield API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
from typing import Literal

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import Field

from app.api.deps import AuthorizationDeniedError
from app.api.v1.admin import router as admin_v1_router
from app.api.v1.approvals import router as approvals_v1_router
from app.api.v1.authority import mount_authority_router
from app.api.v1.audit import router as audit_v1_router
from app.api.v1.auth import router as auth_v1_router
from app.api.v1.cluster import router as cluster_v1_router
from app.api.v1.contracts import router as contracts_v1_router
from app.api.v1.executions import router as executions_v1_router
from app.db.database import ContractDatabase
from app.schemas.v1.common import API_VERSION_V1, BaseContractModel
from app.schemas.v1.errors import ErrorCode, ErrorDetail, ErrorResponse
from app.services.approval_service import ApprovalConflictError
from app.services.audit_service import AuditEventNotFoundError
from app.services.auth_service import AuthService
from app.services.contract_service import ContractNotFoundError
from app.services.execution_service import ExecutionNotFoundError
from app.utils.security import validate_security_configuration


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


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Validate security config, initialize SQLite, and bootstrap admin on startup."""
    validate_security_configuration()
    database = ContractDatabase()
    database.init_db()
    AuthService(database=database).provision_initial_admin_from_env()
    application.state.database = database
    yield


app = FastAPI(
    title="AgentShield API",
    description="Security Gateway for Autonomous AI Agents",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(ContractNotFoundError)
def handle_contract_not_found(
    _request: Request,
    exc: ContractNotFoundError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope when a contract UUID is missing."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.CONTRACT_NOT_FOUND,
            message=str(exc),
            details={"contract_id": str(exc.contract_id)},
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content=payload.model_dump(mode="json"),
    )


@app.exception_handler(AuthorizationDeniedError)
def handle_authorization_denied(
    _request: Request,
    exc: AuthorizationDeniedError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope on RBAC or ownership denial."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.FORBIDDEN,
            message=exc.message,
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content=payload.model_dump(mode="json"),
    )


@app.exception_handler(ExecutionNotFoundError)
def handle_execution_not_found(
    _request: Request,
    exc: ExecutionNotFoundError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope when an execution UUID is missing."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.CONTRACT_NOT_FOUND,
            message=str(exc),
            details={"execution_id": str(exc.execution_id)},
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content=payload.model_dump(mode="json"),
    )


@app.exception_handler(ApprovalConflictError)
def handle_approval_conflict(
    _request: Request,
    exc: ApprovalConflictError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope on approval state or binding conflicts."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=exc.code,
            message=exc.message,
            field=exc.field,
            details=exc.details,
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content=payload.model_dump(mode="json"),
    )


@app.exception_handler(AuditEventNotFoundError)
def handle_audit_event_not_found(
    _request: Request,
    exc: AuditEventNotFoundError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope when an audit event UUID is missing."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.AUDIT_EVENT_NOT_FOUND,
            message=str(exc),
            details={"event_id": str(exc.event_id)},
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content=payload.model_dump(mode="json"),
    )


@app.exception_handler(AuthorizationDeniedError)
def handle_authorization_denied(
    _request: Request,
    exc: AuthorizationDeniedError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope on RBAC or ownership denial."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.FORBIDDEN,
            message=exc.message,
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content=payload.model_dump(mode="json"),
    )


@app.exception_handler(ExecutionNotFoundError)
def handle_execution_not_found(
    _request: Request,
    exc: ExecutionNotFoundError,
) -> JSONResponse:
    """Return a standard ErrorResponse envelope when an execution UUID is missing."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=ErrorCode.CONTRACT_NOT_FOUND,
            message=str(exc),
            details={"execution_id": str(exc.execution_id)},
        ),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content=payload.model_dump(mode="json"),
    )


v1_router = APIRouter(prefix="/api/v1")


@app.get("/", response_model=RootResponse, tags=["Root"])
def read_root() -> RootResponse:
    """Return basic service metadata for AgentShield API."""
    return RootResponse()


@app.get("/health", response_model=HealthResponse, tags=["Health"])
def health_check() -> HealthResponse:
    """Return unversioned service health status."""
    return _health_payload()


@v1_router.get("/health", response_model=HealthResponse, tags=["Health"])
def health_check_v1() -> HealthResponse:
    """Return v1-prefixed service health status."""
    return _health_payload()


v1_router.include_router(auth_v1_router)
v1_router.include_router(admin_v1_router)
v1_router.include_router(contracts_v1_router)
v1_router.include_router(approvals_v1_router)
v1_router.include_router(executions_v1_router)
v1_router.include_router(audit_v1_router)
v1_router.include_router(cluster_v1_router)
v1_router.include_router(cluster_v1_router)
app.include_router(v1_router)
mount_authority_router(app, os.environ.get("GATEWAY_SHARED_SECRET"))
