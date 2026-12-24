"""Restaurant discovery, menu retrieval, and delivery ETA endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_optional_user
from app.core.database import get_db
from app.models import User
from app.schemas.catalog import (
    DeliveryETAResponse,
    MenuResponse,
    RestaurantListResponse,
    RestaurantResponse,
    VegType,
)
from app.services.catalog_service import (
    CatalogNotFoundError,
    CatalogValidationError,
    get_restaurant_by_id,
    get_restaurant_eta,
    get_restaurant_menu,
    list_restaurants,
)
from app.services.profile_service import get_or_create_profile

router = APIRouter(prefix="/restaurants", tags=["restaurants"])


@router.get("", response_model=RestaurantListResponse)
def search_restaurants(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_user)] = None,
    city: str | None = Query(default=None, max_length=64),
    cuisine: str | None = Query(default=None, max_length=64),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    is_open: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=150),
    veg_type: VegType | None = Query(default=None),
    price_band: int | None = Query(default=None, ge=1, le=3),
    max_eta: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> RestaurantListResponse:
    """Search restaurants by city, cuisine, rating, availability, veg_type, price_band, max_eta, and name."""
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    if max_eta is not None and current_user is not None:
        profile = get_or_create_profile(db, current_user)
        delivery_lat = profile.delivery_lat
        delivery_lng = profile.delivery_lng

    try:
        return list_restaurants(
            db,
            city=city,
            cuisine=cuisine,
            min_rating=min_rating,
            is_open=is_open,
            search=search,
            veg_type=veg_type,
            price_band=price_band,
            max_eta=max_eta,
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
            limit=limit,
            offset=offset,
        )
    except CatalogValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get("/{restaurant_id}", response_model=RestaurantResponse)
def get_restaurant(
    restaurant_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> RestaurantResponse:
    """Return details and current open/closed availability for a restaurant."""
    try:
        restaurant = get_restaurant_by_id(db, restaurant_id)
    except CatalogNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return RestaurantResponse.model_validate(restaurant)


@router.get("/{restaurant_id}/menu", response_model=MenuResponse)
def get_menu(
    restaurant_id: str,
    db: Annotated[Session, Depends(get_db)],
    veg_type: VegType | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> MenuResponse:
    """Retrieve and filter dishes for a restaurant (respects spice_level 0-5)."""
    try:
        return get_restaurant_menu(
            db,
            restaurant_id,
            veg_type=veg_type,
            jain_friendly=jain_friendly,
            exclude_allergens=exclude_allergens,
            min_spice_level=min_spice_level,
            max_spice_level=max_spice_level,
            min_price=min_price,
            max_price=max_price,
            limit=limit,
            offset=offset,
        )
    except CatalogNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CatalogValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get("/{restaurant_id}/eta", response_model=DeliveryETAResponse)
def calculate_eta(
    restaurant_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    dish_id: str | None = Query(default=None, max_length=16),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lng: float | None = Query(default=None, ge=-180.0, le=180.0),
) -> DeliveryETAResponse:
    """Calculate delivery ETA using optional lat/lng override or user profile coordinates."""
    if (lat is None) != (lng is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Both lat and lng query parameters must be provided together.",
        )

    profile = get_or_create_profile(db, current_user)
    delivery_lat = lat if lat is not None else profile.delivery_lat
    delivery_lng = lng if lng is not None else profile.delivery_lng

    try:
        return get_restaurant_eta(
            db,
            restaurant_id,
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
            dish_id=dish_id,
        )
    except CatalogNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
