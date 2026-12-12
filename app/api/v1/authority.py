"""Private backend authority API consumed only by the read gateway."""

from __future__ import annotations

import hmac
import os
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.deps import get_contract_database
from app.db.database import ContractDatabase
from app.services.authority_service import AuthorityOutcome, AuthorityService, GatewayClaimRequest

GATEWAY_SECRET_ENV = "GATEWAY_SHARED_SECRET"


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"reason_code": "UNAUTHORIZED"},
    )


def create_authority_router() -> APIRouter:
    router = APIRouter(prefix="/internal/v1/authority", tags=["Internal authority"])

    def require_gateway_secret(
        x_gateway_secret: str | None = Header(default=None, alias="X-Gateway-Secret"),
        database: ContractDatabase = Depends(get_contract_database),
    ) -> None:
        expected = os.environ.get(GATEWAY_SECRET_ENV, "")
        if not expected or not x_gateway_secret or not hmac.compare_digest(
            x_gateway_secret.encode("utf-8"), expected.encode("utf-8")
        ):
            try:
                AuthorityService(database).audit_unauthorized()
            except Exception:
                pass
            raise _unauthorized()

    @router.get("/{contract_id}/current", dependencies=[Depends(require_gateway_secret)])
    def current_authority(
        contract_id: UUID,
        database: ContractDatabase = Depends(get_contract_database),
    ) -> JSONResponse:
        try:
            payload = AuthorityService(database).current(contract_id)
            return JSONResponse(
                status_code=200,
                content=jsonable_encoder(payload),
                media_type="application/json",
            )
        except AuthorityOutcome as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={"reason_code": exc.reason_code},
            )
        except Exception:
            return JSONResponse(status_code=500, content={"reason_code": "AUTHORITY_UNAVAILABLE"})

    @router.post("/{contract_id}/claim", dependencies=[Depends(require_gateway_secret)])
    async def claim_action(
        contract_id: UUID,
        request: Request,
        database: ContractDatabase = Depends(get_contract_database),
    ) -> JSONResponse:
        try:
            try:
                payload = GatewayClaimRequest.model_validate(await request.json())
            except Exception:
                AuthorityService(database).audit_invalid_claim(contract_id)
                return JSONResponse(status_code=422, content={"reason_code": "INVALID_ACTION"})
            refusal = AuthorityService(database).claim(contract_id, payload)
            if refusal is not None:
                return JSONResponse(status_code=409, content={"reason_code": refusal})
            return JSONResponse(status_code=200, content={"claimed": True})
        except Exception:
            return JSONResponse(status_code=500, content={"reason_code": "AUTHORITY_UNAVAILABLE"})

    return router


def mount_authority_router(application: object, secret: str | None) -> bool:
    """Mount the private API only when a non-blank shared secret is configured."""
    if secret is None or not secret.strip():
        return False
    application.include_router(create_authority_router())  # type: ignore[attr-defined]
    return True
