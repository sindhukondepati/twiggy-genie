"""Protected user profile endpoints with strict per-user isolation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import ensure_self_user_access, get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas.profile import ProfilePatchRequest, ProfileResponse, ProfileUpdateRequest
from app.services.profile_service import (
    ProfileValidationError,
    get_or_create_profile,
    patch_profile,
    replace_profile,
)

router = APIRouter(tags=["profile"])


@router.get("/profile", response_model=ProfileResponse)
def get_my_profile(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileResponse:
    """Retrieve the authenticated user's profile."""
    profile = get_or_create_profile(db, current_user)
    return ProfileResponse.model_validate(profile)


@router.put("/profile", response_model=ProfileResponse)
def update_my_profile(
    payload: ProfileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileResponse:
    """Replace the authenticated user's profile preferences."""
    profile = replace_profile(db, current_user, payload)
    return ProfileResponse.model_validate(profile)


@router.patch("/profile", response_model=ProfileResponse)
def patch_my_profile(
    payload: ProfilePatchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileResponse:
    """Partially update the authenticated user's profile preferences."""
    try:
        profile = patch_profile(db, current_user, payload)
    except ProfileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return ProfileResponse.model_validate(profile)


@router.get("/users/{user_id}/profile", response_model=ProfileResponse)
def get_user_profile_by_id(
    user_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileResponse:
    """Retrieve a profile by user_id (strictly limited to the authenticated owner)."""
    ensure_self_user_access(user_id, current_user)
    profile = get_or_create_profile(db, current_user)
    return ProfileResponse.model_validate(profile)


@router.put("/users/{user_id}/profile", response_model=ProfileResponse)
def update_user_profile_by_id(
    user_id: str,
    payload: ProfileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileResponse:
    """Replace a profile by user_id (strictly limited to the authenticated owner)."""
    ensure_self_user_access(user_id, current_user)
    profile = replace_profile(db, current_user, payload)
    return ProfileResponse.model_validate(profile)


@router.patch("/users/{user_id}/profile", response_model=ProfileResponse)
def patch_user_profile_by_id(
    user_id: str,
    payload: ProfilePatchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileResponse:
    """Partially update a profile by user_id (strictly limited to the authenticated owner)."""
    ensure_self_user_access(user_id, current_user)
    try:
        profile = patch_profile(db, current_user, payload)
    except ProfileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return ProfileResponse.model_validate(profile)
