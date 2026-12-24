"""Authenticated order preview, placement, history, tracking, and cancellation routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas.order import (
    HighValueConfirmRequest,
    HighValueConfirmationResponse,
    OrderCancelRequest,
    OrderPlaceRequest,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatusAdvanceRequest,
    OrderTrackingResponse,
)
from app.services.order_service import (
    OrderConflictError,
    OrderForbiddenError,
    OrderNotFoundError,
    OrderValidationError,
    advance_order_status,
    cancel_order,
    create_high_value_confirmation,
    create_order_preview,
    get_order_for_user,
    get_order_tracking_for_user,
    list_user_orders,
    place_order_from_confirmation,
)

router = APIRouter(prefix="/orders", tags=["orders"])


def _handle_order_error(exc: Exception) -> HTTPException | JSONResponse:
    if isinstance(exc, OrderNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, OrderForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, OrderConflictError):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": str(exc), "code": exc.code},
            headers={"X-Error-Code": exc.code},
        )
    if isinstance(exc, OrderValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    raise exc


@router.post("/preview", response_model=OrderPreviewResponse)
def preview_order(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create an expiring preview confirmation from the active cart without placing an order."""
    try:
        return create_order_preview(db, current_user)
    except (OrderNotFoundError, OrderConflictError, OrderValidationError) as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc


@router.post("/confirm-high-value", response_model=HighValueConfirmationResponse, status_code=status.HTTP_201_CREATED)
def confirm_high_value_order(
    payload: HighValueConfirmRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Issue a distinct secondary confirmation bound to a high-value (> ₹2,000) preview."""
    try:
        return create_high_value_confirmation(
            db,
            current_user,
            confirmation_id=payload.confirmation_id,
        )
    except (
        OrderNotFoundError,
        OrderForbiddenError,
        OrderConflictError,
        OrderValidationError,
    ) as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: OrderPlaceRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Place an order using a valid, unexpired confirmation ID belonging to the user."""
    try:
        return place_order_from_confirmation(
            db,
            current_user,
            confirmation_id=payload.confirmation_id,
            high_value_confirmation_id=payload.high_value_confirmation_id,
            notes=payload.notes,
        )
    except (
        OrderNotFoundError,
        OrderForbiddenError,
        OrderConflictError,
        OrderValidationError,
    ) as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc


@router.get("", response_model=list[OrderResponse])
def get_order_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[OrderResponse]:
    """List placed orders belonging exclusively to the authenticated user."""
    return list_user_orders(db, current_user)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order_detail(
    order_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Retrieve a single order by ID (strictly limited to the owning user)."""
    try:
        return get_order_for_user(db, order_id, current_user)
    except OrderForbiddenError as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc


@router.get("/{order_id}/tracking", response_model=OrderTrackingResponse)
def get_order_tracking(
    order_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Retrieve order tracking status and lifecycle timestamps for the owning user."""
    try:
        return get_order_tracking_for_user(db, order_id, current_user)
    except OrderForbiddenError as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc


@router.post("/{order_id}/status/advance", response_model=OrderTrackingResponse)
def simulate_status_advance(
    order_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    payload: OrderStatusAdvanceRequest | None = Body(default=None),
):
    """Advance order to its next valid lifecycle status (controlled simulator)."""
    target = payload.target_status if payload is not None else None
    try:
        return advance_order_status(db, order_id, current_user, target_status=target)
    except (OrderForbiddenError, OrderConflictError) as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_user_order(
    order_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    payload: OrderCancelRequest | None = Body(default=None),
):
    """Cancel an order belonging to the authenticated user if still cancellable."""
    reason = payload.reason if payload is not None else None
    try:
        return cancel_order(db, order_id, current_user, reason=reason)
    except (OrderForbiddenError, OrderConflictError) as exc:
        err = _handle_order_error(exc)
        if isinstance(err, JSONResponse):
            return err
        raise err from exc
