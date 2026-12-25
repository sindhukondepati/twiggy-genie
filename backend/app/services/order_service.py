"""Order preview, transactional placement, history, tracking, and cancellation."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Cart, CartItem, Order, OrderConfirmation, OrderItem, Restaurant, User
from app.schemas.cart import CartResponse
from app.schemas.order import (
    HighValueConfirmationResponse,
    OrderItemResponse,
    OrderPreviewItem,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatus,
    OrderTimestampsResponse,
    OrderTrackingResponse,
)
from app.services.cart_service import (
    CartConflictError,
    CartNotFoundError,
    CartRuleViolationError,
    validate_cart_for_order,
)
from app.services.profile_service import get_or_create_profile

ORDER_LIFECYCLE: tuple[OrderStatus, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

NEXT_STATUS_MAP: dict[str, OrderStatus] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}

STATUS_TIMESTAMP_FIELD: dict[str, str] = {
    "PLACED": "placed_at",
    "ACCEPTED": "accepted_at",
    "PREPARING": "preparing_at",
    "OUT_FOR_DELIVERY": "out_for_delivery_at",
    "DELIVERED": "delivered_at",
    "CANCELLED": "cancelled_at",
}

CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})


class OrderNotFoundError(Exception):
    """Raised when an order or confirmation record does not exist."""


class OrderForbiddenError(Exception):
    """Raised when a user tries to access or mutate another user's order/confirmation."""


class OrderConflictError(Exception):
    """Raised on expired/reused confirmation, price drift, or invalid status transitions."""

    def __init__(self, message: str, *, code: str = "CONFLICT") -> None:
        super().__init__(message)
        self.code = code


class OrderValidationError(Exception):
    """Raised on invalid order request state (e.g., empty cart or restriction violation)."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _supports_for_update(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def _compute_cart_snapshot_hash(cart_view: CartResponse) -> str:
    """Compute a deterministic SHA-256 digest of restaurant, dish IDs, quantities, and unit prices."""
    canonical = {
        "restaurant_id": cart_view.restaurant_id,
        "items": sorted(
            (
                {
                    "dish_id": item.dish_id,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                }
                for item in cart_view.items
            ),
            key=lambda row: row["dish_id"],
        ),
        "total_amount": cart_view.total_amount,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _build_timestamps(order: Order) -> OrderTimestampsResponse:
    return OrderTimestampsResponse(
        placed_at=order.placed_at,
        accepted_at=order.accepted_at,
        preparing_at=order.preparing_at,
        out_for_delivery_at=order.out_for_delivery_at,
        delivered_at=order.delivered_at,
        cancelled_at=order.cancelled_at,
    )


def _build_order_response(order: Order) -> OrderResponse:
    ordered_items = sorted(order.items, key=lambda item: item.id)
    return OrderResponse(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant is not None else None,
        cart_id=order.cart_id,
        status=order.status,
        total_amount=order.total_amount,
        delivery_address=order.delivery_address,
        delivery_lat=order.delivery_lat,
        delivery_lng=order.delivery_lng,
        estimated_eta_minutes=order.estimated_eta_minutes,
        notes=order.notes,
        cancellation_reason=order.cancellation_reason,
        is_cancellable=order.status in CANCELLABLE_STATUSES,
        items=[OrderItemResponse.model_validate(item) for item in ordered_items],
        timestamps=_build_timestamps(order),
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def _build_tracking_response(order: Order) -> OrderTrackingResponse:
    return OrderTrackingResponse(
        order_id=order.id,
        status=order.status,
        next_status=NEXT_STATUS_MAP.get(order.status),
        is_cancellable=order.status in CANCELLABLE_STATUSES,
        estimated_eta_minutes=order.estimated_eta_minutes,
        cancellation_reason=order.cancellation_reason,
        timestamps=_build_timestamps(order),
    )


def _load_order_with_details(db: Session, order_id: str, *, for_update: bool = False) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
        .options(selectinload(Order.restaurant), selectinload(Order.items))
    )
    if for_update and _supports_for_update(db):
        stmt = stmt.with_for_update(of=Order)
    return db.scalar(stmt)


def _get_owned_order(db: Session, order_id: str, user: User, *, for_update: bool = False) -> Order:
    order = _load_order_with_details(db, order_id, for_update=for_update)
    if order is None or order.user_id != user.id:
        raise OrderForbiddenError("Not authorized to access or modify this order.")
    return order


def create_order_preview(db: Session, user: User) -> OrderPreviewResponse:
    """Validate active cart and generate an expiring preview confirmation without placing an order."""
    try:
        preparation = validate_cart_for_order(db, user)
    except CartConflictError as exc:
        raise OrderConflictError(str(exc)) from exc
    except CartRuleViolationError as exc:
        raise OrderValidationError(str(exc)) from exc
    except CartNotFoundError as exc:
        raise OrderNotFoundError(str(exc)) from exc

    cart_view = preparation.cart
    assert cart_view.restaurant_id is not None and cart_view.restaurant_name is not None

    settings = get_settings()
    now = _utc_now()
    expires_at = now + timedelta(minutes=settings.order_confirmation_expire_minutes)

    profile = get_or_create_profile(db, user)
    delivery_address = profile.delivery_address
    delivery_lat = profile.delivery_lat
    delivery_lng = profile.delivery_lng

    confirmation = OrderConfirmation(
        order_id=None,
        cart_id=cart_view.id,
        user_id=user.id,
        confirmation_type="standard",
        status="pending",
        quoted_total=cart_view.total_amount,
        cart_snapshot_hash=_compute_cart_snapshot_hash(cart_view),
        confirmation_token=secrets.token_urlsafe(32),
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()
    db.refresh(confirmation)

    preview_items = [
        OrderPreviewItem(
            dish_id=item.dish_id,
            dish_name=item.dish_name,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_total=item.line_total,
        )
        for item in cart_view.items
    ]

    threshold = settings.high_value_order_threshold
    return OrderPreviewResponse(
        confirmation_id=confirmation.id,
        confirmation_status=confirmation.status,
        expires_at=expires_at,
        cart_id=cart_view.id,
        restaurant_id=cart_view.restaurant_id,
        restaurant_name=cart_view.restaurant_name,
        items=preview_items,
        item_count=cart_view.item_count,
        subtotal=cart_view.subtotal,
        total_amount=cart_view.total_amount,
        delivery_address=delivery_address,
        delivery_lat=delivery_lat,
        delivery_lng=delivery_lng,
        eta=cart_view.eta,
        requires_high_value_confirmation=cart_view.total_amount > threshold,
        high_value_threshold=threshold,
    )


def create_high_value_confirmation(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
) -> HighValueConfirmationResponse:
    """Create a distinct secondary single-use confirmation bound to a high-value preview."""
    settings = get_settings()
    threshold = settings.high_value_order_threshold

    stmt = select(OrderConfirmation).where(OrderConfirmation.id == confirmation_id)
    if _supports_for_update(db):
        stmt = stmt.with_for_update()

    preview = db.scalar(stmt)
    if preview is None:
        raise OrderNotFoundError(f"Confirmation '{confirmation_id}' not found.")
    if preview.user_id != user.id:
        raise OrderForbiddenError("Not authorized to confirm another user's order preview.")
    if preview.confirmation_type != "standard":
        raise OrderConflictError(
            "Secondary confirmation must reference an active preview confirmation.",
            code="INVALID_CONFIRMATION_TYPE",
        )
    if preview.status != "pending" or preview.order_id is not None:
        raise OrderConflictError("This preview confirmation has already been used or is no longer active.")

    now = _utc_now()
    expires_at = _as_utc(preview.expires_at)
    if expires_at is not None and now >= expires_at:
        preview.status = "expired"
        db.commit()
        raise OrderConflictError("This confirmation has expired. Please generate a new order preview.")

    try:
        preparation = validate_cart_for_order(db, user, commit_price_sync=False)
    except CartConflictError as exc:
        db.rollback()
        raise OrderConflictError(str(exc)) from exc
    except CartRuleViolationError as exc:
        db.rollback()
        raise OrderValidationError(str(exc)) from exc
    except CartNotFoundError as exc:
        db.rollback()
        raise OrderNotFoundError(str(exc)) from exc

    cart_view = preparation.cart
    if preview.cart_id is not None and cart_view.id != preview.cart_id:
        db.rollback()
        raise OrderConflictError("Active cart does not match the previewed cart.")
    current_snapshot_hash = _compute_cart_snapshot_hash(cart_view)
    if (
        cart_view.total_amount != preview.quoted_total
        or not preview.cart_snapshot_hash
        or current_snapshot_hash != preview.cart_snapshot_hash
    ):
        db.rollback()
        raise OrderConflictError(
            "Cart contents or prices have changed since preview. Please generate a new order preview.",
            code="CART_SNAPSHOT_MISMATCH",
        )
    if cart_view.total_amount <= threshold:
        db.rollback()
        raise OrderConflictError(
            f"Order total ₹{cart_view.total_amount} does not exceed the ₹{threshold:,} high-value threshold.",
            code="HIGH_VALUE_CONFIRMATION_NOT_REQUIRED",
        )

    # Supersede any prior pending secondary confirmation for this preview so only one is active.
    prior_stmt = select(OrderConfirmation).where(
        OrderConfirmation.parent_confirmation_id == preview.id,
        OrderConfirmation.confirmation_type == "high_value",
        OrderConfirmation.status == "pending",
    )
    if _supports_for_update(db):
        prior_stmt = prior_stmt.with_for_update()
    for prior in db.scalars(prior_stmt).all():
        prior.status = "superseded"

    hv_expires_at = min(
        expires_at or (now + timedelta(minutes=settings.order_confirmation_expire_minutes)),
        now + timedelta(minutes=settings.order_confirmation_expire_minutes),
    )
    hv_confirmation = OrderConfirmation(
        order_id=None,
        cart_id=cart_view.id,
        parent_confirmation_id=preview.id,
        user_id=user.id,
        confirmation_type="high_value",
        status="pending",
        quoted_total=cart_view.total_amount,
        cart_snapshot_hash=current_snapshot_hash,
        confirmation_token=secrets.token_urlsafe(32),
        reason=f"Secondary explicit confirmation for order total ₹{cart_view.total_amount} > ₹{threshold:,}.",
        expires_at=hv_expires_at,
    )
    db.add(hv_confirmation)
    db.commit()
    db.refresh(hv_confirmation)

    return HighValueConfirmationResponse(
        confirmation_id=preview.id,
        high_value_confirmation_id=hv_confirmation.id,
        confirmation_status=hv_confirmation.status,
        quoted_total=hv_confirmation.quoted_total,
        high_value_threshold=threshold,
        expires_at=hv_expires_at,
    )


def place_order_from_confirmation(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
    high_value_confirmation_id: str | None = None,
    notes: str | None = None,
) -> OrderResponse:
    """Transactionally validate confirmation(s) + cart and create an immutable placed order."""
    settings = get_settings()
    threshold = settings.high_value_order_threshold

    stmt = select(OrderConfirmation).where(OrderConfirmation.id == confirmation_id)
    if _supports_for_update(db):
        stmt = stmt.with_for_update()

    confirmation = db.scalar(stmt)
    if confirmation is None:
        raise OrderNotFoundError(f"Confirmation '{confirmation_id}' not found.")

    if confirmation.user_id != user.id:
        raise OrderForbiddenError("Not authorized to use another user's confirmation.")

    if confirmation.confirmation_type != "standard":
        db.rollback()
        raise OrderConflictError(
            "A preview confirmation is required as confirmation_id.",
            code="INVALID_CONFIRMATION_TYPE",
        )

    if confirmation.status != "pending" or confirmation.order_id is not None:
        raise OrderConflictError("This confirmation has already been used or is no longer active.")

    now = _utc_now()
    expires_at = _as_utc(confirmation.expires_at)
    if expires_at is not None and now >= expires_at:
        confirmation.status = "expired"
        db.commit()
        raise OrderConflictError("This confirmation has expired. Please generate a new order preview.")

    # Revalidate active cart, restaurant availability, dietary/allergen rules, and DB prices
    # without committing early so the OrderConfirmation FOR UPDATE lock stays held.
    try:
        preparation = validate_cart_for_order(db, user, commit_price_sync=False)
    except CartConflictError as exc:
        db.rollback()
        raise OrderConflictError(str(exc)) from exc
    except CartRuleViolationError as exc:
        db.rollback()
        raise OrderValidationError(str(exc)) from exc
    except CartNotFoundError as exc:
        db.rollback()
        raise OrderNotFoundError(str(exc)) from exc

    cart_view = preparation.cart
    if confirmation.cart_id is not None and cart_view.id != confirmation.cart_id:
        db.rollback()
        raise OrderConflictError("Active cart does not match the previewed cart.")

    current_snapshot_hash = _compute_cart_snapshot_hash(cart_view)
    if (
        cart_view.total_amount != confirmation.quoted_total
        or not confirmation.cart_snapshot_hash
        or current_snapshot_hash != confirmation.cart_snapshot_hash
    ):
        db.rollback()
        raise OrderConflictError(
            "Cart contents or prices have changed since preview. Please generate a new order preview.",
            code="CART_SNAPSHOT_MISMATCH",
        )

    # Server-enforced high-value gate: authoritative DB total > ₹2,000 requires a distinct
    # secondary confirmation bound to this user, cart, preview confirmation, and price snapshot.
    hv_confirmation: OrderConfirmation | None = None
    if cart_view.total_amount > threshold:
        hv_id = (high_value_confirmation_id or "").strip()
        if not hv_id or hv_id == confirmation.id:
            db.rollback()
            raise OrderConflictError(
                f"Order total ₹{cart_view.total_amount} exceeds the ₹{threshold:,} high-value threshold. "
                "A distinct secondary high-value confirmation is required.",
                code="HIGH_VALUE_CONFIRMATION_REQUIRED",
            )

        hv_stmt = select(OrderConfirmation).where(OrderConfirmation.id == hv_id)
        if _supports_for_update(db):
            hv_stmt = hv_stmt.with_for_update()
        hv_confirmation = db.scalar(hv_stmt)
        if hv_confirmation is None:
            db.rollback()
            raise OrderNotFoundError(f"High-value confirmation '{hv_id}' not found.")
        if hv_confirmation.user_id != user.id:
            db.rollback()
            raise OrderForbiddenError("Not authorized to use another user's high-value confirmation.")
        if hv_confirmation.confirmation_type != "high_value":
            db.rollback()
            raise OrderConflictError(
                "Provided secondary confirmation is not a valid high-value confirmation.",
                code="INVALID_HIGH_VALUE_CONFIRMATION",
            )
        if hv_confirmation.parent_confirmation_id != confirmation.id:
            db.rollback()
            raise OrderConflictError(
                "High-value confirmation does not match this order preview.",
                code="HIGH_VALUE_CONFIRMATION_MISMATCH",
            )
        if hv_confirmation.cart_id != cart_view.id:
            db.rollback()
            raise OrderConflictError(
                "High-value confirmation does not match the active cart.",
                code="HIGH_VALUE_CONFIRMATION_MISMATCH",
            )
        if (
            hv_confirmation.quoted_total != cart_view.total_amount
            or not hv_confirmation.cart_snapshot_hash
            or hv_confirmation.cart_snapshot_hash != current_snapshot_hash
        ):
            db.rollback()
            raise OrderConflictError(
                "Cart contents or prices changed after high-value confirmation. Please confirm again.",
                code="HIGH_VALUE_CONFIRMATION_PRICE_DRIFT",
            )
        if hv_confirmation.status != "pending" or hv_confirmation.order_id is not None:
            db.rollback()
            raise OrderConflictError(
                "This high-value confirmation has already been used or is no longer active.",
                code="HIGH_VALUE_CONFIRMATION_USED",
            )
        hv_expires_at = _as_utc(hv_confirmation.expires_at)
        if hv_expires_at is not None and now >= hv_expires_at:
            hv_confirmation.status = "expired"
            db.commit()
            raise OrderConflictError(
                "This high-value confirmation has expired. Please confirm again.",
                code="HIGH_VALUE_CONFIRMATION_EXPIRED",
            )

    cart_stmt = (
        select(Cart)
        .where(Cart.id == cart_view.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
    )
    if _supports_for_update(db):
        cart_stmt = cart_stmt.with_for_update(of=Cart)
    cart = db.scalar(cart_stmt)
    if cart is None or cart.status != "active" or not cart.items:
        db.rollback()
        raise OrderConflictError("Active cart is no longer available for placement.")

    restaurant = db.get(Restaurant, cart_view.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        db.rollback()
        raise OrderConflictError("Restaurant is currently closed and cannot accept orders.")

    profile = get_or_create_profile(db, user)
    estimated_eta = cart_view.eta.estimated_eta_minutes if cart_view.eta is not None else None

    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_id=cart.id,
        status="PLACED",
        total_amount=cart_view.total_amount,
        delivery_address=profile.delivery_address,
        delivery_lat=profile.delivery_lat,
        delivery_lng=profile.delivery_lng,
        estimated_eta_minutes=estimated_eta,
        notes=notes,
        placed_at=now,
    )

    try:
        db.add(order)
        db.flush()

        for item in cart_view.items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=item.dish_id,
                    dish_name_snapshot=item.dish_name,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    line_total=item.line_total,
                )
            )

        confirmation.order_id = order.id
        confirmation.status = "confirmed"
        confirmation.confirmed_at = now
        if hv_confirmation is not None:
            hv_confirmation.order_id = order.id
            hv_confirmation.status = "confirmed"
            hv_confirmation.confirmed_at = now
        cart.status = "checked_out"

        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise OrderConflictError("Duplicate order placement detected for this confirmation or cart.") from exc

    loaded = _load_order_with_details(db, order.id)
    assert loaded is not None
    return _build_order_response(loaded)


def list_user_orders(db: Session, user: User) -> list[OrderResponse]:
    """Return all placed orders belonging strictly to the authenticated user."""
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .options(selectinload(Order.restaurant), selectinload(Order.items))
    )
    orders = db.scalars(stmt).all()
    return [_build_order_response(order) for order in orders]


def get_order_for_user(db: Session, order_id: str, user: User) -> OrderResponse:
    """Return detailed order information strictly for its owning user."""
    order = _get_owned_order(db, order_id, user)
    return _build_order_response(order)


def get_order_tracking_for_user(db: Session, order_id: str, user: User) -> OrderTrackingResponse:
    """Return current status, allowed next status, and lifecycle timestamps."""
    order = _get_owned_order(db, order_id, user)
    return _build_tracking_response(order)


def advance_order_status(
    db: Session,
    order_id: str,
    user: User,
    *,
    target_status: OrderStatus | None = None,
) -> OrderTrackingResponse:
    """Advance an order one valid step along PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    order = _get_owned_order(db, order_id, user, for_update=True)

    if order.status in ("DELIVERED", "CANCELLED"):
        raise OrderConflictError(
            f"Order '{order.id}' is in terminal status '{order.status}' and cannot transition further."
        )

    expected_next = NEXT_STATUS_MAP.get(order.status)
    if expected_next is None:
        raise OrderConflictError(f"No valid transition exists from status '{order.status}'.")

    if target_status is not None and target_status != expected_next:
        raise OrderConflictError(
            f"Invalid status transition from '{order.status}' to '{target_status}'. "
            f"Only '{expected_next}' is allowed."
        )

    now = _utc_now()
    order.status = expected_next
    setattr(order, STATUS_TIMESTAMP_FIELD[expected_next], now)
    db.commit()

    loaded = _load_order_with_details(db, order.id)
    assert loaded is not None
    return _build_tracking_response(loaded)


def cancel_order(
    db: Session,
    order_id: str,
    user: User,
    *,
    reason: str | None = None,
) -> OrderResponse:
    """Cancel an order belonging to the authenticated user if still cancellable."""
    order = _get_owned_order(db, order_id, user, for_update=True)

    if order.status == "CANCELLED":
        raise OrderConflictError(f"Order '{order.id}' is already cancelled.")

    if order.status not in CANCELLABLE_STATUSES:
        raise OrderConflictError(
            f"Order '{order.id}' in status '{order.status}' can no longer be cancelled. "
            "Cancellation is only permitted in PLACED or ACCEPTED status."
        )

    now = _utc_now()
    order.status = "CANCELLED"
    order.cancelled_at = now
    order.cancellation_reason = reason
    db.commit()

    loaded = _load_order_with_details(db, order.id)
    assert loaded is not None
    return _build_order_response(loaded)
