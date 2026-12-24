"""Authentication business logic for user signup and login."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models import User, UserProfile
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest, UserResponse


class EmailAlreadyRegisteredError(Exception):
    """Raised when attempting to register with an already-existing email."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials do not match an active user."""


def _build_auth_response(user: User) -> AuthResponse:
    access_token, expires_in = create_access_token(subject=user.id)
    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


def signup_user(db: Session, payload: SignupRequest) -> AuthResponse:
    """Create a new User and initial empty UserProfile atomically."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise EmailAlreadyRegisteredError("An account with this email already exists.")

    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        is_active=True,
    )
    user.profile = UserProfile(allergens=[])

    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyRegisteredError("An account with this email already exists.") from exc

    db.refresh(user)
    return _build_auth_response(user)


def login_user(db: Session, payload: LoginRequest) -> AuthResponse:
    """Verify user credentials and issue a signed JWT access token."""
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not user.is_active:
        raise InvalidCredentialsError("Invalid email or password.")

    if not verify_password(payload.password, user.hashed_password):
        raise InvalidCredentialsError("Invalid email or password.")

    return _build_auth_response(user)
