"""Delivery distance and ETA calculation helpers."""

from __future__ import annotations

import math

from app.schemas.catalog import DeliveryETAResponse

EARTH_RADIUS_KM = 6371.0
DEFAULT_DELIVERY_SPEED_KMPH = 20.0  # 3 minutes per km urban delivery estimate
MIN_TRAVEL_MINUTES = 5


def haversine_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def calculate_travel_minutes(
    distance_km: float,
    speed_kmph: float = DEFAULT_DELIVERY_SPEED_KMPH,
) -> int:
    """Convert distance in km into integer travel minutes with a minimum dispatch buffer."""
    raw_minutes = (distance_km / speed_kmph) * 60.0
    return max(MIN_TRAVEL_MINUTES, math.ceil(raw_minutes))


def build_delivery_eta(
    *,
    restaurant_id: str,
    restaurant_lat: float,
    restaurant_lng: float,
    prep_minutes: int | None,
    prep_minutes_basis: str,
    delivery_lat: float | None,
    delivery_lng: float | None,
) -> DeliveryETAResponse:
    """Build a safe ETA response, gracefully handling missing user coordinates."""
    if delivery_lat is None or delivery_lng is None:
        return DeliveryETAResponse(
            restaurant_id=restaurant_id,
            coordinates_available=False,
            prep_minutes=prep_minutes,
            prep_minutes_basis=prep_minutes_basis,
            distance_km=None,
            travel_minutes=None,
            estimated_eta_minutes=None,
            note="Delivery coordinates are not set. Add delivery_lat and delivery_lng to your profile or pass them as query parameters.",
        )

    distance = round(haversine_distance_km(restaurant_lat, restaurant_lng, delivery_lat, delivery_lng), 2)
    travel_minutes = calculate_travel_minutes(distance)
    estimated_total = (prep_minutes + travel_minutes) if prep_minutes is not None else None

    return DeliveryETAResponse(
        restaurant_id=restaurant_id,
        coordinates_available=True,
        prep_minutes=prep_minutes,
        prep_minutes_basis=prep_minutes_basis,
        distance_km=distance,
        travel_minutes=travel_minutes,
        estimated_eta_minutes=estimated_total,
    )
