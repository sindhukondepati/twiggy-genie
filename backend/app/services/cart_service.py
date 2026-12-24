"""Shopping cart management, business rules, and server-side total calculation."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.allergens import normalize_allergen_name
from app.models import Cart, CartItem, Dish, Restaurant, User, UserProfile
from app.schemas.cart import CartItemResponse, CartPreparationResponse, CartResponse
from app.services.eta_service import build_delivery_eta
from app.services.profile_service import get_or_create_profile

MAX_ITEM_QUANTITY = 100
ACTIVE_CART_UNIQUE_INDEX = "uq_carts_user_active"


class CartNotFoundError(Exception):
    """Raised when a requested cart or cart item does not exist."""


class CartForbiddenError(Exception):
    """Raised when a user tries to access or modify another user's cart."""


class CartConflictError(Exception):
    """Raised on restaurant availability or single-restaurant cart conflicts."""


class CartRuleViolationError(Exception):
    """Raised on dietary, allergen, empty-cart, or quantity-bound violations."""


def check_dish_restrictions(dish: Dish, profile: UserProfile) -> None:
    """Validate dish compatibility with the user's dietary and allergen preferences."""
    diet = profile.diet
    if diet == "jain":
        if dish.veg_type != "veg" or not dish.jain_friendly:
            raise CartRuleViolationError(
                f"Dish '{dish.name}' ({dish.id}) is not Jain-friendly and violates your 'jain' diet preference."
            )
    elif diet == "veg":
        if dish.veg_type != "veg":
            raise CartRuleViolationError(
                f"Dish '{dish.name}' ({dish.id}) has veg_type='{dish.veg_type}' and violates your 'veg' diet preference."
            )
    elif diet == "eggetarian":
        if dish.veg_type == "nonveg":
            raise CartRuleViolationError(
                f"Dish '{dish.name}' ({dish.id}) is non-vegetarian and violates your 'eggetarian' diet preference."
            )

    profile_allergens = {
        normalize_allergen_name(a) for a in (profile.allergens or []) if a.strip()
    }
    dish_allergens = {
        normalize_allergen_name(a) for a in (dish.allergens or []) if a.strip()
    }
    conflicts = sorted(profile_allergens & dish_allergens)
    if conflicts:
        joined = ", ".join(conflicts)
        raise CartRuleViolationError(
            f"Dish '{dish.name}' ({dish.id}) contains restricted allergen(s): {joined}."
        )


def _supports_for_update(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def _ensure_restaurant_open(restaurant: Restaurant | None) -> Restaurant:
    if restaurant is None:
        raise CartConflictError("Restaurant is unavailable.")
    if not restaurant.is_open:
        raise CartConflictError(
            f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed and cannot accept items."
        )
    return restaurant


def _load_cart_with_items(db: Session, cart_id: str, *, for_update: bool = False) -> Cart | None:
    stmt = (
        select(Cart)
        .where(Cart.id == cart_id)
        .execution_options(populate_existing=True)
        .options(
            selectinload(Cart.restaurant),
            selectinload(Cart.items).selectinload(CartItem.dish),
        )
    )
    if for_update and _supports_for_update(db):
        stmt = stmt.with_for_update(of=Cart)
    return db.scalar(stmt)


def _is_active_cart_unique_violation(exc: IntegrityError) -> bool:
    """Return True only for uniqueness conflicts on the active-cart partial index."""
    orig = exc.orig
    if orig is None:
        return False

    # PostgreSQL (psycopg v3 / psycopg2) unique_violation SQLSTATE is 23505.
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate == "23505":
        diag = getattr(orig, "diag", None)
        constraint_name = getattr(diag, "constraint_name", None)
        if constraint_name is not None:
            return constraint_name == ACTIVE_CART_UNIQUE_INDEX
        return ACTIVE_CART_UNIQUE_INDEX in str(orig)

    # SQLite fallback text for partial unique index on carts(user_id).
    orig_lower = str(orig).lower()
    if "unique constraint failed: carts.user_id" in orig_lower:
        return True
    return False


def _query_active_cart(db: Session, user_id: str, *, for_update: bool = False) -> Cart | None:
    stmt = (
        select(Cart)
        .where(Cart.user_id == user_id, Cart.status == "active")
        .order_by(Cart.created_at.desc())
        .execution_options(populate_existing=True)
        .options(
            selectinload(Cart.restaurant),
            selectinload(Cart.items).selectinload(CartItem.dish),
        )
    )
    if for_update and _supports_for_update(db):
        stmt = stmt.with_for_update(of=Cart)
    return db.scalar(stmt)


def get_or_create_active_cart(db: Session, user: User, *, for_update: bool = False) -> Cart:
    """Return the authenticated user's active cart, creating one if absent.

    Recovers safely when concurrent first-time requests race on the
    `uq_carts_user_active` partial unique index by rolling back the failed
    transaction and reloading the winning active cart.
    """
    user_id = user.id
    cart = _query_active_cart(db, user_id, for_update=for_update)
    if cart is not None:
        return cart

    cart = Cart(user_id=user_id, status="active")
    db.add(cart)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if not _is_active_cart_unique_violation(exc):
            raise
        existing = _query_active_cart(db, user_id, for_update=for_update)
        if existing is None:
            raise
        return existing

    loaded = _load_cart_with_items(db, cart.id, for_update=for_update)
    assert loaded is not None
    return loaded


def get_cart_by_id_for_user(db: Session, cart_id: str, user: User) -> Cart:
    """Fetch a cart by ID strictly for its owning user (prevents enumeration)."""
    cart = _load_cart_with_items(db, cart_id)
    if cart is None or cart.user_id != user.id:
        raise CartForbiddenError("Not authorized to access this cart.")
    return cart


def build_cart_response(
    db: Session,
    cart: Cart,
    profile: UserProfile,
    *,
    commit_price_sync: bool = True,
) -> CartResponse:
    """Build cart response with authoritative server-side DB prices and totals."""
    ordered_items = sorted(cart.items, key=lambda item: item.id)
    price_dirty = False
    item_responses: list[CartItemResponse] = []
    subtotal = 0
    item_count = 0
    max_prep = 0

    for item in ordered_items:
        dish = item.dish
        # Always trust current database price rather than any stale or client value.
        authoritative_price = dish.price
        if item.unit_price != authoritative_price:
            item.unit_price = authoritative_price
            price_dirty = True

        line_total = authoritative_price * item.quantity
        subtotal += line_total
        item_count += item.quantity
        max_prep = max(max_prep, dish.prep_minutes)

        item_responses.append(
            CartItemResponse(
                id=item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                prep_minutes=dish.prep_minutes,
                quantity=item.quantity,
                unit_price=authoritative_price,
                line_total=line_total,
            )
        )

    if price_dirty:
        if commit_price_sync:
            db.commit()
            db.refresh(cart)
        else:
            db.flush()

    restaurant = cart.restaurant
    eta = None
    if restaurant is not None and ordered_items:
        eta = build_delivery_eta(
            restaurant_id=restaurant.id,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            prep_minutes=max_prep,
            prep_minutes_basis="cart_max_prep",
            delivery_lat=profile.delivery_lat,
            delivery_lng=profile.delivery_lng,
        )

    return CartResponse(
        id=cart.id,
        user_id=cart.user_id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant is not None else None,
        restaurant_is_open=restaurant.is_open if restaurant is not None else None,
        status=cart.status,
        items=item_responses,
        item_count=item_count,
        subtotal=subtotal,
        total_amount=subtotal,
        eta=eta,
        created_at=cart.created_at,
        updated_at=cart.updated_at,
    )


def add_item_to_cart(
    db: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int,
) -> CartResponse:
    """Validate and add a dish to the authenticated user's active cart."""
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CartNotFoundError(f"Dish '{dish_id}' not found.")

    restaurant = _ensure_restaurant_open(db.get(Restaurant, dish.restaurant_id))
    profile = get_or_create_profile(db, user)
    check_dish_restrictions(dish, profile)

    cart = get_or_create_active_cart(db, user, for_update=True)

    if cart.items and cart.restaurant_id is not None and cart.restaurant_id != restaurant.id:
        raise CartConflictError(
            f"Cart already contains items from restaurant '{cart.restaurant_id}'. "
            "Only one restaurant is allowed per cart; remove existing items before switching restaurants."
        )

    existing_item = next((item for item in cart.items if item.dish_id == dish.id), None)
    if existing_item is not None:
        new_quantity = existing_item.quantity + quantity
        if new_quantity > MAX_ITEM_QUANTITY:
            raise CartRuleViolationError(
                f"Total quantity for dish '{dish.id}' cannot exceed {MAX_ITEM_QUANTITY}."
            )
        existing_item.quantity = new_quantity
        existing_item.unit_price = dish.price
    else:
        cart.restaurant_id = restaurant.id
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            )
        )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise CartConflictError(
            "Cart was modified concurrently. Please retry adding the item."
        ) from exc
    db.expire(cart)
    refreshed = _load_cart_with_items(db, cart.id)
    assert refreshed is not None
    return build_cart_response(db, refreshed, profile)


def _get_owned_cart_item(db: Session, item_id: str, user: User) -> tuple[Cart, CartItem]:
    item = db.scalar(
        select(CartItem)
        .where(CartItem.id == item_id)
        .options(
            selectinload(CartItem.cart).selectinload(Cart.restaurant),
            selectinload(CartItem.dish),
        )
    )
    if item is None:
        raise CartNotFoundError(f"Cart item '{item_id}' not found.")
    if item.cart.user_id != user.id:
        raise CartForbiddenError("Not authorized to modify another user's cart item.")
    if item.cart.status != "active":
        raise CartConflictError("Cannot modify items in an inactive cart.")
    return item.cart, item


def update_cart_item_quantity(
    db: Session,
    user: User,
    *,
    item_id: str,
    quantity: int,
) -> CartResponse:
    """Update quantity of a cart item owned by the authenticated user."""
    cart, item = _get_owned_cart_item(db, item_id, user)
    _ensure_restaurant_open(db.get(Restaurant, item.dish.restaurant_id))

    profile = get_or_create_profile(db, user)
    check_dish_restrictions(item.dish, profile)

    item.quantity = quantity
    item.unit_price = item.dish.price
    db.commit()

    refreshed = _load_cart_with_items(db, cart.id)
    assert refreshed is not None
    return build_cart_response(db, refreshed, profile)


def remove_cart_item(db: Session, user: User, *, item_id: str) -> CartResponse:
    """Remove an item from the authenticated user's active cart."""
    cart, item = _get_owned_cart_item(db, item_id, user)
    db.delete(item)
    db.flush()

    remaining_count = len(db.scalars(select(CartItem.id).where(CartItem.cart_id == cart.id)).all())
    if remaining_count == 0:
        cart.restaurant_id = None

    db.commit()
    refreshed = _load_cart_with_items(db, cart.id)
    assert refreshed is not None
    profile = get_or_create_profile(db, user)
    return build_cart_response(db, refreshed, profile)


def validate_cart_for_order(
    db: Session,
    user: User,
    *,
    commit_price_sync: bool = True,
) -> CartPreparationResponse:
    """Validate that the active cart is ready for ordering (no order is created here)."""
    cart = get_or_create_active_cart(db, user)
    if not cart.items:
        raise CartRuleViolationError("Cart is empty. Add at least one dish before proceeding.")

    _ensure_restaurant_open(db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None)
    profile = get_or_create_profile(db, user)

    for item in cart.items:
        if item.dish is None:
            raise CartNotFoundError(f"Dish '{item.dish_id}' is no longer available.")
        if item.dish.restaurant_id != cart.restaurant_id:
            raise CartConflictError("Cart contains dishes from multiple restaurants.")
        check_dish_restrictions(item.dish, profile)

    cart_response = build_cart_response(
        db, cart, profile, commit_price_sync=commit_price_sync
    )
    return CartPreparationResponse(ready_for_order=True, cart=cart_response)
