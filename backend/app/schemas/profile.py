"""Pydantic schemas for user profile preferences."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.allergens import normalize_allergen_list

DietPreference = Literal["veg", "nonveg", "jain", "eggetarian"]


def _normalize_allergens(values: list[str]) -> list[str]:
    return normalize_allergen_list(values, max_items=20, max_length=50)


class _BaseProfilePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: DietPreference | None = None
    allergens: list[str] | None = None
    city: str | None = Field(default=None, max_length=64)
    default_budget: int | None = Field(default=None, gt=0, le=1_000_000)
    delivery_address: str | None = Field(default=None, max_length=500)
    delivery_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    @field_validator("allergens", mode="after")
    @classmethod
    def validate_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return _normalize_allergens(value)

    @field_validator("city", "delivery_address", mode="after")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class ProfileUpdateRequest(_BaseProfilePayload):
    """Full replacement payload for PUT /profile."""

    allergens: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_coordinate_pair(self) -> "ProfileUpdateRequest":
        if (self.delivery_lat is None) != (self.delivery_lng is None):
            raise ValueError("delivery_lat and delivery_lng must both be provided or both be null.")
        return self


class ProfilePatchRequest(_BaseProfilePayload):
    """Partial update payload for PATCH /profile and PATCH /users/{user_id}/profile."""


class ProfileResponse(BaseModel):
    """Authenticated user's profile response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    diet: DietPreference | None = None
    allergens: list[str]
    city: str | None = None
    default_budget: int | None = None
    delivery_address: str | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    created_at: datetime
    updated_at: datetime
