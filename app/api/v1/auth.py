"""Authentication endpoints for AgentShield API v1."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_contract_database, get_current_user
from app.db.database import ContractDatabase
from app.schemas.v1.auth import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.schemas.v1.errors import ErrorResponse
from app.services.auth_service import (
    AgentIdClaimDeniedError,
    AuthenticationError,
    AuthService,
    UserAlreadyExistsError,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def get_auth_service(
    database: ContractDatabase = Depends(get_contract_database),
) -> AuthService:
    """Build an AuthService wired to the configured database."""
    return AuthService(database=database)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new AGENT account",
    responses={
        409: {"model": ErrorResponse, "description": "Username already exists"},
    },
)
def register(
    payload: UserRegisterRequest,
    service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Register a new user with the least-privileged AGENT role."""
    try:
        return service.register_user(payload)
    except AgentIdClaimDeniedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except UserAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate and obtain a JWT access token",
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials"},
    },
)
def login(
    payload: UserLoginRequest,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Verify username/password with Argon2 and return a signed JWT."""
    try:
        return service.login(payload)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Return the authenticated user's profile",
)
def read_current_user(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:
    """Return the verified JWT principal's profile."""
    return current_user
