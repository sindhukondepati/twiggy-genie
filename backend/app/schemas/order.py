"""Pydantic schemas for order preview, placement, history, tracking, and cancellation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalog import DeliveryETAResponse

OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


class OrderPreviewItem(BaseModel):
    """Server-priced itemized line entry returned by order preview."""

    dish_id: str
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int


class OrderPreviewResponse(BaseModel):
    """Order preview generated from a validated active cart (no order row created)."""

    confirmation_id: str
    confirmation_status: str
    expires_at: datetime
    cart_id: str
    restaurant_id: str
    restaurant_name: str
    items: list[OrderPreviewItem]
    item_count: int
    subtotal: int
    total_amount: int
    delivery_address: str | None
    delivery_lat: float | None
    delivery_lng: float | None
    eta: DeliveryETAResponse | None
    requires_high_value_confirmation: bool = False
    high_value_threshold: int = 2000


class HighValueConfirmRequest(BaseModel):
    """Payload to mint a distinct secondary confirmation for orders above threshold."""

    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=1, max_length=36)


class HighValueConfirmationResponse(BaseModel):
    """Secondary single-use confirmation bound to a preview, user, cart, and total."""

    confirmation_id: str
    high_value_confirmation_id: str
    confirmation_status: str
    quoted_total: int
    high_value_threshold: int
    expires_at: datetime


class OrderPlaceRequest(BaseModel):
    """Payload to place an order using an unexpired confirmation ID.

    NOTE: `extra="forbid"` rejects client-submitted prices, totals, or user IDs.
    """

    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=1, max_length=36)
    high_value_confirmation_id: str | None = Field(default=None, min_length=1, max_length=36)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("notes", mode="after")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class OrderStatusAdvanceRequest(BaseModel):
    """Optional payload for controlled order lifecycle simulation."""

    model_config = ConfigDict(extra="forbid")

    target_status: OrderStatus | None = None


class OrderCancelRequest(BaseModel):
    """Optional payload when cancelling an order."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason", mode="after")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class OrderItemResponse(BaseModel):
    """Immutable dish snapshot saved on a placed order."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    dish_id: str
    dish_name_snapshot: str
    quantity: int
    unit_price: int
    line_total: int


class OrderTimestampsResponse(BaseModel):
    """Lifecycle timestamps exposed for order tracking."""

    placed_at: datetime | None = None
    accepted_at: datetime | None = None
    preparing_at: datetime | None = None
    out_for_delivery_at: datetime | None = None
    delivered_at: datetime | None = None
    cancelled_at: datetime | None = None


class OrderResponse(BaseModel):
    """Full order record belonging to the authenticated user."""

    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str | None = None
    cart_id: str | None = None
    status: OrderStatus
    total_amount: int
    delivery_address: str | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    estimated_eta_minutes: int | None = None
    notes: str | None = None
    cancellation_reason: str | None = None
    is_cancellable: bool
    items: list[OrderItemResponse]
    timestamps: OrderTimestampsResponse
    created_at: datetime
    updated_at: datetime


class OrderTrackingResponse(BaseModel):
    """Concise order tracking status and lifecycle timeline."""

    order_id: str
    status: OrderStatus
    next_status: OrderStatus | None = None
    is_cancellable: bool
    estimated_eta_minutes: int | None = None
    cancellation_reason: str | None = None
    timestamps: OrderTimestampsResponse
