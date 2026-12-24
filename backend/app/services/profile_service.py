"""User profile retrieval and update logic scoped strictly to the owning user."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, UserProfile
from app.schemas.profile import ProfilePatchRequest, ProfileUpdateRequest


class ProfileValidationError(Exception):
    """Raised when a profile update would produce an invalid persisted state."""


def get_or_create_profile(db: Session, user: User) -> UserProfile:
    """Fetch the user's profile, creating an empty row if absent."""
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is not None:
        return profile

    profile = UserProfile(user_id=user.id, allergens=[])
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def replace_profile(db: Session, user: User, payload: ProfileUpdateRequest) -> UserProfile:
    """Replace all editable preference fields on the authenticated user's profile."""
    profile = get_or_create_profile(db, user)
    profile.diet = payload.diet
    profile.allergens = payload.allergens
    profile.city = payload.city
    profile.default_budget = payload.default_budget
    profile.delivery_address = payload.delivery_address
    profile.delivery_lat = payload.delivery_lat
    profile.delivery_lng = payload.delivery_lng

    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def patch_profile(db: Session, user: User, payload: ProfilePatchRequest) -> UserProfile:
    """Apply a partial update while preserving unspecified fields and coordinate integrity."""
    profile = get_or_create_profile(db, user)
    updates = payload.model_dump(exclude_unset=True)

    if "allergens" in updates and updates["allergens"] is None:
        raise ProfileValidationError("allergens cannot be null; pass [] to clear allergens.")

    new_lat = updates.get("delivery_lat", profile.delivery_lat)
    new_lng = updates.get("delivery_lng", profile.delivery_lng)
    if (new_lat is None) != (new_lng is None):
        raise ProfileValidationError(
            "delivery_lat and delivery_lng must both be set or both be null."
        )

    for field_name, value in updates.items():
        setattr(profile, field_name, value)

    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile
