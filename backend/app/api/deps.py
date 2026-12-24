"""FastAPI dependencies for authentication and database access."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import TokenValidationError, decode_access_token
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Validate Bearer JWT token and return the authenticated active User."""
    auth_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise auth_error

    try:
        payload = decode_access_token(credentials.credentials)
    except TokenValidationError as exc:
        raise auth_error from exc

    user_id = payload["sub"]
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise auth_error

    return user


def get_optional_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User | None:
    """Return authenticated User when Authorization header is present, else None.

    If an Authorization header IS supplied, it must be a valid Bearer JWT for an
    active user; malformed or expired tokens still raise HTTP 401.
    """
    if credentials is None:
        return None
    return get_current_user(credentials, db)


def ensure_self_user_access(target_user_id: str, current_user: User) -> None:
    """Enforce strict object-level authorization so users only access their own records."""
    if target_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access or modify another user's profile.",
        )
