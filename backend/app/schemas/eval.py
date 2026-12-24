"""Pydantic schemas for the isolated evaluation token endpoint."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.allergens import ALLERGEN_ALIASES, normalize_allergen_list
from app.schemas.auth import UserResponse
from app.schemas.profile import DietPreference, ProfileResponse

__all__ = ["ALLERGEN_ALIASES", "EvalTokenRequest", "EvalTokenResponse"]


class EvalTokenRequest(BaseModel):
    """Payload for POST /api/eval/token creating a fresh isolated eval user."""

    model_config = ConfigDict(extra="forbid")

    diet: DietPreference
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str | None = Field(default=None, max_length=64)
    budget: int | None = Field(default=None, gt=0, le=1_000_000)
    delivery_address: str | None = Field(default=None, max_length=500)
    delivery_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    delivery_lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    @field_validator("allergens", mode="after")
    @classmethod
    def normalize_allergens(cls, values: list[str]) -> list[str]:
        return normalize_allergen_list(values, max_items=20, max_length=50)

    @field_validator("city", "delivery_address", mode="after")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class EvalTokenResponse(BaseModel):
    """Response containing a fresh Bearer JWT and created eval user/profile.

    Exposes both `token` (external evaluator contract) and `access_token`
    (backward-compatible OAuth2-style field) with the exact same JWT value.
    """

    token: str
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse
    profile: ProfileResponse
