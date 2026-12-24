"""Authenticated shopping cart endpoints with strict per-user isolation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas.cart import (
    CartItemAddRequest,
    CartItemUpdateRequest,
    CartPreparationResponse,
    CartResponse,
)
from app.services.cart_service import (
    CartConflictError,
    CartForbiddenError,
    CartNotFoundError,
    CartRuleViolationError,
    add_item_to_cart,
    build_cart_response,
    get_cart_by_id_for_user,
    get_or_create_active_cart,
    remove_cart_item,
    update_cart_item_quantity,
    validate_cart_for_order,
)
from app.services.profile_service import get_or_create_profile

router = APIRouter(tags=["cart"])


def _handle_cart_error(exc: Exception) -> HTTPException:
    if isinstance(exc, CartNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, CartForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, CartConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, CartRuleViolationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    raise exc


@router.get("/cart", response_model=CartResponse)
def get_active_cart(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartResponse:
    """Retrieve (or create) the authenticated user's active cart."""
    profile = get_or_create_profile(db, current_user)
    cart = get_or_create_active_cart(db, current_user)
    return build_cart_response(db, cart, profile)


@router.get("/carts/{cart_id}", response_model=CartResponse)
def get_cart_by_id(
    cart_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartResponse:
    """Retrieve a specific cart by ID (strictly limited to its owning user)."""
    try:
        cart = get_cart_by_id_for_user(db, cart_id, current_user)
    except CartForbiddenError as exc:
        raise _handle_cart_error(exc) from exc
    profile = get_or_create_profile(db, current_user)
    return build_cart_response(db, cart, profile)


@router.post("/cart/items", response_model=CartResponse, status_code=status.HTTP_201_CREATED)
def add_cart_item(
    payload: CartItemAddRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartResponse:
    """Add a dish to the authenticated user's active cart."""
    try:
        return add_item_to_cart(
            db,
            current_user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
        )
    except (CartNotFoundError, CartConflictError, CartRuleViolationError) as exc:
        raise _handle_cart_error(exc) from exc


@router.patch("/cart/items/{item_id}", response_model=CartResponse)
def patch_cart_item(
    item_id: str,
    payload: CartItemUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartResponse:
    """Update the quantity of an item in the authenticated user's active cart."""
    try:
        return update_cart_item_quantity(
            db,
            current_user,
            item_id=item_id,
            quantity=payload.quantity,
        )
    except (
        CartNotFoundError,
        CartForbiddenError,
        CartConflictError,
        CartRuleViolationError,
    ) as exc:
        raise _handle_cart_error(exc) from exc


@router.delete("/cart/items/{item_id}", response_model=CartResponse)
def delete_cart_item(
    item_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartResponse:
    """Remove an item from the authenticated user's active cart."""
    try:
        return remove_cart_item(db, current_user, item_id=item_id)
    except (CartNotFoundError, CartForbiddenError, CartConflictError) as exc:
        raise _handle_cart_error(exc) from exc


@router.post("/cart/validate", response_model=CartPreparationResponse)
def prepare_cart_for_order(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartPreparationResponse:
    """Validate active cart availability, dietary/allergen compliance, and DB totals."""
    try:
        return validate_cart_for_order(db, current_user)
    except (CartNotFoundError, CartConflictError, CartRuleViolationError) as exc:
        raise _handle_cart_error(exc) from exc
