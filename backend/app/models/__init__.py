"""Export all SQLAlchemy ORM models so Alembic metadata discovery sees every table."""

from app.models.base import Base
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.user import User, UserProfile

__all__ = [
    "Base",
    "User",
    "UserProfile",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "OrderConfirmation",
]
