"""Password hashing (Argon2) and JWT token utilities for AgentShield."""

from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from pydantic import BaseModel

from app.schemas.v1.auth import UserRole

_PASSWORD_HASHER = PasswordHasher()
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)
_JWT_ALGORITHM = "HS256"
_MIN_PROD_JWT_SECRET_BYTES = 32
_MAX_JWT_EXPIRE_MINUTES = 1440


class TokenError(Exception):
    """Raised when a JWT access token is missing, malformed, or expired."""


class TokenPayload(BaseModel):
    """Validated claims extracted from a verified JWT access token."""

    sub: UUID
    username: str
    role: UserRole
    agent_id: str | None = None
    exp: datetime
    iat: datetime
    jti: str


def validate_security_configuration() -> None:
    """Fail closed if production environment has weak or invalid security configuration."""
    env = os.environ.get("AGENTSHIELD_ENV", "development").strip().lower()
    if env == "production":
        secret = os.environ.get("AGENTSHIELD_JWT_SECRET", "").strip()
        if not secret:
            raise RuntimeError(
                "AGENTSHIELD_JWT_SECRET must be set to a non-empty value when AGENTSHIELD_ENV=production."
            )
        if len(secret.encode("utf-8")) < _MIN_PROD_JWT_SECRET_BYTES:
            raise RuntimeError(
                f"AGENTSHIELD_JWT_SECRET must be at least {_MIN_PROD_JWT_SECRET_BYTES} bytes in production."
            )
        raw_exp = os.environ.get("AGENTSHIELD_JWT_EXPIRE_MINUTES")
        if raw_exp is not None:
            try:
                minutes = int(raw_exp)
            except ValueError as exc:
                raise RuntimeError(
                    "AGENTSHIELD_JWT_EXPIRE_MINUTES must be a valid integer in production."
                ) from exc
            if not 1 <= minutes <= _MAX_JWT_EXPIRE_MINUTES:
                raise RuntimeError(
                    f"AGENTSHIELD_JWT_EXPIRE_MINUTES must be between 1 and {_MAX_JWT_EXPIRE_MINUTES} in production."
                )
        admin_user = os.environ.get("AGENTSHIELD_ADMIN_USERNAME", "").strip()
        admin_pass = os.environ.get("AGENTSHIELD_ADMIN_PASSWORD", "")
        if admin_user and admin_pass and len(admin_pass) < 8:
            raise RuntimeError(
                "AGENTSHIELD_ADMIN_PASSWORD must be at least 8 characters in production."
            )


def get_jwt_secret() -> str:
    """Return the JWT signing secret from environment or dev-only fallback."""
    validate_security_configuration()
    env = os.environ.get("AGENTSHIELD_ENV", "development").strip().lower()
    configured = os.environ.get("AGENTSHIELD_JWT_SECRET", "").strip()
    if env == "production":
        return configured
    return configured or _EPHEMERAL_DEV_SECRET


def get_jwt_expire_minutes() -> int:
    """Return configured JWT expiration in minutes."""
    raw = os.environ.get("AGENTSHIELD_JWT_EXPIRE_MINUTES", "60")
    try:
        minutes = int(raw)
        return minutes if 1 <= minutes <= _MAX_JWT_EXPIRE_MINUTES else 60
    except ValueError:
        return 60


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(
    *,
    user_id: UUID,
    username: str,
    role: UserRole,
    agent_id: str | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed HS256 JWT access token and return (token, expires_in_seconds)."""
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=get_jwt_expire_minutes())
    exp = now + delta
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role.value,
        "agent_id": agent_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid4()),
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm=_JWT_ALGORITHM)
    return token, int(delta.total_seconds())


def decode_access_token(token: str) -> TokenPayload:
    """Decode and validate a JWT access token."""
    try:
        claims = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[_JWT_ALGORITHM],
            options={"require": ["sub", "username", "role", "exp", "iat", "jti"]},
        )
        return TokenPayload.model_validate(claims)
    except (jwt.PyJWTError, ValueError) as exc:
        raise TokenError("Invalid or expired authentication token.") from exc
