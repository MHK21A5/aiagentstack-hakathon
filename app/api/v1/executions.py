"""Execution management endpoints for AgentShield API v1."""

from __future__ import annotations

import os
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import get_contract_database, require_roles
from app.db.database import ContractDatabase
from app.execution.base import ExecutionAdapter
from app.execution.sandbox import LocalMockSandboxAdapter
from app.execution.gateway_client import GatewayExecutionAdapter
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.errors import ErrorResponse
from app.schemas.v1.executions import ExecutionRequest, ExecutionResponse
from app.services.execution_service import ExecutionService

router = APIRouter(prefix="/executions", tags=["Executions"])


def get_execution_adapter(request: Request) -> ExecutionAdapter:
    """Resolve the configured ExecutionAdapter from app state or default mock."""
    adapter = getattr(request.app.state, "execution_adapter", None)
    if adapter is None:
        mode = os.environ.get("AGENTSHIELD_EXECUTOR", "mock").strip().lower()
        if mode == "gateway":
            adapter = GatewayExecutionAdapter.from_env()
        elif mode == "mock":
            adapter = LocalMockSandboxAdapter()
        else:
            raise RuntimeError("Execution adapter configuration is invalid")
        request.app.state.execution_adapter = adapter
    return adapter


def get_execution_service(
    database: ContractDatabase = Depends(get_contract_database),
    adapter: ExecutionAdapter = Depends(get_execution_adapter),
) -> ExecutionService:
    """Build an ExecutionService wired to the database and isolated adapter."""
    return ExecutionService(database=database, adapter=adapter)


@router.post(
    "",
    response_model=ExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute an authorized contract in the isolated sandbox",
    responses={
        401: {"model": ErrorResponse, "description": "Authentication required"},
        403: {"model": ErrorResponse, "description": "Insufficient permissions or ownership"},
        404: {"model": ErrorResponse, "description": "Contract not found"},
    },
)
def execute_contract(
    payload: ExecutionRequest,
    actor: UserResponse = Depends(require_roles(UserRole.AGENT, UserRole.ADMIN)),
    service: ExecutionService = Depends(get_execution_service),
) -> ExecutionResponse:
    """Validate all security invariants and execute an authorized contract."""
    return service.execute_contract(
        contract_id=payload.contract_id,
        actor=actor,
        execution_note=payload.objective,
    )


@router.get(
    "",
    response_model=list[ExecutionResponse],
    status_code=status.HTTP_200_OK,
    summary="List executions visible to the authenticated role",
)
def list_executions(
    actor: UserResponse = Depends(
        require_roles(
            UserRole.AGENT,
            UserRole.APPROVER,
            UserRole.ADMIN,
            UserRole.AUDITOR,
        )
    ),
    service: ExecutionService = Depends(get_execution_service),
) -> list[ExecutionResponse]:
    """List execution records respecting AGENT ownership."""
    return service.list_executions(actor=actor)


@router.get(
    "/{execution_id}",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve an execution record by UUID",
    responses={
        403: {"model": ErrorResponse, "description": "Ownership or role check failed"},
        404: {"model": ErrorResponse, "description": "Execution not found"},
    },
)
def get_execution(
    execution_id: UUID,
    actor: UserResponse = Depends(
        require_roles(
            UserRole.AGENT,
            UserRole.APPROVER,
            UserRole.ADMIN,
            UserRole.AUDITOR,
        )
    ),
    service: ExecutionService = Depends(get_execution_service),
) -> ExecutionResponse:
    """Retrieve a single execution record by UUID."""
    return service.get_execution(execution_id=execution_id, actor=actor)
