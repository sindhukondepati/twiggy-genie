"""Pydantic schemas for shopping cart management."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.catalog import DeliveryETAResponse, VegType


class CartItemAddRequest(BaseModel):
    """Payload to add a dish to the authenticated user's active cart.

    NOTE: `extra="forbid"` rejects client-submitted prices, totals, or user IDs.
    """

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, gt=0, le=100)


class CartItemUpdateRequest(BaseModel):
    """Payload to update quantity of an existing cart item."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(gt=0, le=100)


class CartItemResponse(BaseModel):
    """Detailed cart line item using server-side database dish prices."""

    id: str
    dish_id: str
    dish_name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int
    quantity: int
    unit_price: int
    line_total: int


class CartResponse(BaseModel):
    """Authenticated user's shopping cart with server-computed totals and ETA."""

    id: str
    user_id: str
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    status: str
    items: list[CartItemResponse]
    item_count: int
    subtotal: int
    total_amount: int
    eta: DeliveryETAResponse | None
    created_at: datetime
    updated_at: datetime


class CartPreparationResponse(BaseModel):
    """Validation result confirming whether an active cart is ready for ordering."""

    ready_for_order: bool
    cart: CartResponse
