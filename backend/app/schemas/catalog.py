"""Pydantic schemas for restaurant discovery, menus, and delivery ETA."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

VegType = Literal["veg", "egg", "nonveg"]


class RestaurantResponse(BaseModel):
    """Restaurant catalog record.

    NOTE: `description` is untrusted external text preserved verbatim.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class RestaurantListResponse(BaseModel):
    """Paginated restaurant discovery response."""

    total: int
    limit: int
    offset: int
    items: list[RestaurantResponse]


class DishResponse(BaseModel):
    """Menu dish record preserving original dataset IDs and values."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


class MenuResponse(BaseModel):
    """Restaurant menu listing with availability metadata."""

    restaurant_id: str
    restaurant_name: str
    is_open: bool
    total: int
    limit: int
    offset: int
    items: list[DishResponse]


class DeliveryETAResponse(BaseModel):
    """Delivery ETA calculation combining prep time and Haversine travel time."""

    restaurant_id: str
    coordinates_available: bool
    prep_minutes: int | None
    prep_minutes_basis: str
    distance_km: float | None
    travel_minutes: int | None
    estimated_eta_minutes: int | None
    note: str | None = None
