"""Contract management endpoints for AgentShield API v1."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.db.database import ContractDatabase
from app.schemas.v1.contracts import ContractCreate, ContractResponse
from app.schemas.v1.errors import ErrorResponse
from app.services.contract_service import ContractService

router = APIRouter(prefix="/contracts", tags=["Contracts"])


def get_contract_database(request: Request) -> ContractDatabase:
    """Resolve the initialized ContractDatabase from application state."""
    database = getattr(request.app.state, "database", None)
    if database is None:
        database = ContractDatabase()
        database.init_db()
        request.app.state.database = database
    return database


def get_contract_service(
    database: ContractDatabase = Depends(get_contract_database),
) -> ContractService:
    """Build a ContractService wired to the configured database."""
    return ContractService(database=database)


@router.post(
    "",
    response_model=ContractResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new action contract",
    responses={
        422: {"model": ErrorResponse, "description": "Schema validation failed"},
    },
)
def create_contract(
    payload: ContractCreate,
    service: ContractService = Depends(get_contract_service),
) -> ContractResponse:
    """Validate, policy-evaluate, digest, and persist a new contract."""
    return service.create_contract(payload)


@router.get(
    "",
    response_model=list[ContractResponse],
    status_code=status.HTTP_200_OK,
    summary="List all contracts",
)
def list_contracts(
    service: ContractService = Depends(get_contract_service),
) -> list[ContractResponse]:
    """Return all stored contracts without exposing internal DB metadata."""
    return service.list_contracts()


@router.get(
    "/{contract_id}",
    response_model=ContractResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a contract by UUID",
    responses={
        404: {"model": ErrorResponse, "description": "Contract not found"},
    },
)
def get_contract(
    contract_id: UUID,
    service: ContractService = Depends(get_contract_service),
) -> ContractResponse:
    """Retrieve a single persisted contract by its UUID."""
    return service.get_contract(contract_id)
