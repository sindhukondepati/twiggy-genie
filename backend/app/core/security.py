"""Password hashing (Argon2id) and JWT token helpers."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash

from app.core.config import get_settings

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
ACCESS_TOKEN_TYPE = "access"

password_hash = PasswordHash.recommended()


class TokenValidationError(Exception):
    """Raised when a JWT access token is missing, malformed, expired, or invalid."""


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return password_hash.verify(plain_password, hashed_password)
    except Exception:
        return False


def _get_jwt_algorithm() -> str:
    algorithm = get_settings().jwt_algorithm.upper()
    if algorithm not in ALLOWED_JWT_ALGORITHMS:
        raise ValueError(f"Unsupported JWT algorithm configured: {algorithm}")
    return algorithm


def _get_jwt_secret() -> str:
    secret = get_settings().jwt_secret_key
    if not secret or not secret.strip():
        raise ValueError("JWT_SECRET_KEY must not be empty.")
    return secret


def create_access_token(
    subject: str,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Generate a signed JWT access token and return (token, expires_in_seconds)."""
    settings = get_settings()
    algorithm = _get_jwt_algorithm()
    secret = _get_jwt_secret()

    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=settings.jwt_access_token_expire_minutes)
    expire = now + delta

    payload: dict[str, Any] = {
        "sub": subject,
        "type": ACCESS_TOKEN_TYPE,
        "iat": now,
        "exp": expire,
        "jti": str(uuid.uuid4()),
    }
    encoded = jwt.encode(payload, secret, algorithm=algorithm)
    return encoded, int(delta.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and strictly validate a JWT access token."""
    algorithm = _get_jwt_algorithm()
    secret = _get_jwt_secret()

    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[algorithm],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except InvalidTokenError as exc:
        raise TokenValidationError("Invalid or expired authentication token.") from exc

    if payload.get("type") != ACCESS_TOKEN_TYPE:
        raise TokenValidationError("Invalid token type.")

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise TokenValidationError("Token subject is missing or invalid.")

    return payload
