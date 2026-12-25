"""Restaurant discovery, menu filtering, and ETA query services."""

from __future__ import annotations

from sqlalchemy import exists, func, not_, select
from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergen_name
from app.models import Dish, Restaurant
from app.schemas.catalog import DeliveryETAResponse, DishResponse, MenuResponse, RestaurantListResponse, RestaurantResponse
from app.services.eta_service import build_delivery_eta

VALID_VEG_TYPES: frozenset[str] = frozenset({"veg", "egg", "nonveg"})
VALID_PRICE_BANDS: frozenset[int] = frozenset({1, 2, 3})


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
    veg_type: str | None = None,
    price_band: int | None = None,
    max_eta: int | None = None,
    delivery_lat: float | None = None,
    delivery_lng: float | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RestaurantListResponse:
    """Search and filter restaurants using indexed columns and menu aggregates.

    Mixed-menu classification for `veg_type` (strict, never falsely labels mixed menus veg):
      - "veg": has >= 1 dish AND every dish is veg (no egg or nonveg dishes).
      - "egg": has >= 1 egg dish AND no nonveg dishes.
      - "nonveg": has >= 1 nonveg dish.

    `price_band` filters on the original dataset column `restaurants.price_band` (1, 2, or 3).

    `max_eta` computes restaurant ETA from a single aggregated `AVG(prep_minutes)` query
    (no N+1) plus Haversine travel time using the caller's delivery coordinates. If
    `max_eta` is supplied without valid delivery coordinates, raises
    `CatalogValidationError` rather than returning potentially false-positive estimates.
    """
    if veg_type is not None and veg_type not in VALID_VEG_TYPES:
        raise CatalogValidationError(
            f"Unsupported veg_type '{veg_type}'. Expected one of: {', '.join(sorted(VALID_VEG_TYPES))}."
        )
    if price_band is not None and price_band not in VALID_PRICE_BANDS:
        raise CatalogValidationError(
            f"Unsupported price_band '{price_band}'. Expected 1, 2, or 3."
        )
    if max_eta is not None and max_eta < 1:
        raise CatalogValidationError("max_eta must be a positive integer (>= 1).")
    if max_eta is not None and (delivery_lat is None or delivery_lng is None):
        raise CatalogValidationError(
            "Delivery coordinates (delivery_lat and delivery_lng) are required when filtering by max_eta. "
            "Set your delivery coordinates in your profile and try again."
        )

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
    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)

    if veg_type == "veg":
        has_any_dish = exists(select(1).where(Dish.restaurant_id == Restaurant.id))
        has_non_veg_dish = exists(
            select(1).where(Dish.restaurant_id == Restaurant.id, Dish.veg_type != "veg")
        )
        stmt = stmt.where(has_any_dish, not_(has_non_veg_dish))
    elif veg_type == "egg":
        has_egg_dish = exists(
            select(1).where(Dish.restaurant_id == Restaurant.id, Dish.veg_type == "egg")
        )
        has_nonveg_dish = exists(
            select(1).where(Dish.restaurant_id == Restaurant.id, Dish.veg_type == "nonveg")
        )
        stmt = stmt.where(has_egg_dish, not_(has_nonveg_dish))
    elif veg_type == "nonveg":
        has_nonveg_dish = exists(
            select(1).where(Dish.restaurant_id == Restaurant.id, Dish.veg_type == "nonveg")
        )
        stmt = stmt.where(has_nonveg_dish)

    if max_eta is None:
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int(db.scalar(count_stmt) or 0)
        rows = db.scalars(stmt.order_by(Restaurant.id).offset(offset).limit(limit)).all()
        return RestaurantListResponse(
            total=total,
            limit=limit,
            offset=offset,
            items=[RestaurantResponse.model_validate(row) for row in rows],
        )

    # Single aggregated subquery to avoid N+1 prep-time lookups across restaurants.
    avg_prep_sq = (
        select(
            Dish.restaurant_id.label("restaurant_id"),
            func.avg(Dish.prep_minutes).label("avg_prep"),
        )
        .group_by(Dish.restaurant_id)
        .subquery()
    )
    filtered_ids_sq = stmt.with_only_columns(Restaurant.id).subquery()
    eta_rows = db.execute(
        select(Restaurant, avg_prep_sq.c.avg_prep)
        .join(filtered_ids_sq, Restaurant.id == filtered_ids_sq.c.id)
        .outerjoin(avg_prep_sq, Restaurant.id == avg_prep_sq.c.restaurant_id)
        .order_by(Restaurant.id)
    ).all()

    matched_restaurants: list[Restaurant] = []
    for restaurant, raw_avg_prep in eta_rows:
        avg_prep = round(float(raw_avg_prep)) if raw_avg_prep is not None else None
        eta = build_delivery_eta(
            restaurant_id=restaurant.id,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            prep_minutes=avg_prep,
            prep_minutes_basis="restaurant_avg",
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
        )
        if eta.estimated_eta_minutes is not None and eta.estimated_eta_minutes <= max_eta:
            matched_restaurants.append(restaurant)

    total = len(matched_restaurants)
    paged = matched_restaurants[offset : offset + limit]
    return RestaurantListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[RestaurantResponse.model_validate(row) for row in paged],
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
            cleaned = normalize_allergen_name(part)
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
            if not (excluded & {normalize_allergen_name(a) for a in (dish.allergens or []) if a.strip()})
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
