"""Authenticated provider catalog and persistent proposer registry routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import get_contract_database, require_roles
from app.db.database import ContractDatabase
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.proposers import (
    ProviderCatalogEntry,
    ProposerCreateRequest,
    ProposerEnabledRequest,
    ProposerResponse,
)
from app.services.proposers.registry import (
    ProposerRegistry,
    RegistryError,
    proposer_response,
    provider_catalog,
)

router = APIRouter(prefix="/proposers", tags=["Proposers"])
_CATALOG_ROLES = (UserRole.ADMIN, UserRole.APPROVER, UserRole.AUDITOR)
_LIST_ROLES = (*_CATALOG_ROLES, UserRole.AGENT)


def _providers(request: Request):
    settings = getattr(request.app.state, "proposer_settings", None)
    if settings is None:
        from app.services.proposers.config import load_proposer_settings

        settings = load_proposer_settings()
    return settings.providers


@router.get("/providers", response_model=list[ProviderCatalogEntry])
def list_provider_catalog(
    request: Request,
    _user: UserResponse = Depends(require_roles(*_CATALOG_ROLES)),
) -> list[dict[str, object]]:
    return provider_catalog(_providers(request))


@router.get("", response_model=list[ProposerResponse])
def list_proposers(
    request: Request,
    database: ContractDatabase = Depends(get_contract_database),
    _user: UserResponse = Depends(require_roles(*_LIST_ROLES)),
) -> list[dict[str, object]]:
    providers = _providers(request)
    return [
        proposer_response(item, providers)
        for item in database.list_proposers()
    ]


@router.post("", response_model=ProposerResponse, status_code=status.HTTP_201_CREATED)
def create_proposer(
    payload: ProposerCreateRequest,
    request: Request,
    actor: UserResponse = Depends(require_roles(UserRole.ADMIN)),
    database: ContractDatabase = Depends(get_contract_database),
) -> dict[str, object]:
    try:
        settings = getattr(request.app.state, "proposer_settings", None)
        if settings is None:
            from app.services.proposers.config import load_proposer_settings

            settings = load_proposer_settings()
        return ProposerRegistry(database).register(
            name=payload.name,
            provider_id=payload.provider_id,
            actor=actor,
            providers=settings.providers,
        )
    except RegistryError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code}) from None


@router.patch("/{agent_id}", response_model=ProposerResponse)
def update_proposer(
    agent_id: UUID,
    payload: ProposerEnabledRequest,
    request: Request,
    actor: UserResponse = Depends(require_roles(UserRole.ADMIN)),
    database: ContractDatabase = Depends(get_contract_database),
) -> dict[str, object]:
    try:
        settings = getattr(request.app.state, "proposer_settings", None)
        if settings is None:
            from app.services.proposers.config import load_proposer_settings

            settings = load_proposer_settings()
        return ProposerRegistry(database).set_enabled(
            agent_id=agent_id,
            enabled=payload.enabled,
            actor=actor,
            providers=settings.providers,
        )
    except RegistryError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code}) from None
