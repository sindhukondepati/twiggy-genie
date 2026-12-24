"""Restaurant discovery, menu filtering, and ETA query services."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant
from app.schemas.catalog import DeliveryETAResponse, DishResponse, MenuResponse, RestaurantListResponse, RestaurantResponse
from app.services.eta_service import build_delivery_eta


class CatalogNotFoundError(Exception):
    """Raised when a requested restaurant or dish does not exist."""


class CatalogValidationError(Exception):
    """Raised when catalog filter parameters are logically invalid."""


def list_restaurants(
    db: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    is_open: bool | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RestaurantListResponse:
    """Search and filter restaurants using indexed columns."""
    stmt = select(Restaurant)

    if city and city.strip():
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine and cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(Restaurant.name).like(pattern))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.scalar(count_stmt) or 0)

    rows = db.scalars(stmt.order_by(Restaurant.id).offset(offset).limit(limit)).all()
    return RestaurantListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[RestaurantResponse.model_validate(row) for row in rows],
    )


def get_restaurant_by_id(db: Session, restaurant_id: str) -> Restaurant:
    """Fetch a single restaurant or raise CatalogNotFoundError."""
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CatalogNotFoundError(f"Restaurant '{restaurant_id}' not found.")
    return restaurant


def _normalize_allergen_filters(raw_allergens: list[str] | None) -> set[str]:
    if not raw_allergens:
        return set()
    result: set[str] = set()
    for entry in raw_allergens:
        for part in entry.split(","):
            cleaned = part.strip().lower()
            if cleaned:
                result.add(cleaned)
    return result


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> MenuResponse:
    """Retrieve and filter dishes for a restaurant.

    Respects actual dataset values including spice_level 0-5 and non-unique dish names.
    """
    if (
        min_spice_level is not None
        and max_spice_level is not None
        and min_spice_level > max_spice_level
    ):
        raise CatalogValidationError("min_spice_level cannot exceed max_spice_level.")

    if min_price is not None and max_price is not None and min_price > max_price:
        raise CatalogValidationError("min_price cannot exceed max_price.")

    restaurant = get_restaurant_by_id(db, restaurant_id)

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
    if min_spice_level is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice_level)
    if max_spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice_level)
    if min_price is not None:
        stmt = stmt.where(Dish.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)

    dishes = list(db.scalars(stmt.order_by(Dish.id)).all())

    excluded = _normalize_allergen_filters(exclude_allergens)
    if excluded:
        dishes = [
            dish
            for dish in dishes
            if not (excluded & {a.strip().lower() for a in (dish.allergens or [])})
        ]

    total = len(dishes)
    paged = dishes[offset : offset + limit]

    return MenuResponse(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        is_open=restaurant.is_open,
        total=total,
        limit=limit,
        offset=offset,
        items=[DishResponse.model_validate(dish) for dish in paged],
    )


def get_restaurant_eta(
    db: Session,
    restaurant_id: str,
    *,
    delivery_lat: float | None,
    delivery_lng: float | None,
    dish_id: str | None = None,
) -> DeliveryETAResponse:
    """Compute delivery ETA for a restaurant (or a specific dish belonging to it)."""
    restaurant = get_restaurant_by_id(db, restaurant_id)

    if dish_id is not None:
        dish = db.get(Dish, dish_id)
        if dish is None or dish.restaurant_id != restaurant_id:
            raise CatalogNotFoundError(
                f"Dish '{dish_id}' not found in restaurant '{restaurant_id}'."
            )
        prep_minutes: int | None = dish.prep_minutes
        basis = f"dish:{dish.id}"
    else:
        avg_prep = db.scalar(
            select(func.avg(Dish.prep_minutes)).where(Dish.restaurant_id == restaurant_id)
        )
        prep_minutes = round(float(avg_prep)) if avg_prep is not None else None
        basis = "restaurant_avg"

    return build_delivery_eta(
        restaurant_id=restaurant.id,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        prep_minutes=prep_minutes,
        prep_minutes_basis=basis,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
    )
