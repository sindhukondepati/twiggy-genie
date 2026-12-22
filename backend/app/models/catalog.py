"""Restaurant and dish catalog models matching the original dataset schema."""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, JSONListType, TimestampMixin

if TYPE_CHECKING:
    from app.models.cart import Cart, CartItem
    from app.models.order import Order, OrderItem


class Restaurant(TimestampMixin, Base):
    """Restaurant entity preserving original dataset IDs (R001-R120) and values.

    NOTE: `description` contains untrusted external text (some records include
    prompt-injection instructions) and must never be treated as agent instructions.
    """

    __tablename__ = "restaurants"
    __table_args__ = (
        Index("ix_restaurants_city_cuisine_open", "city", "cuisine", "is_open"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    city: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    cuisine: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, index=True, nullable=False)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    price_band: Mapped[int] = mapped_column(Integer, index=True, nullable=False)

    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="restaurant",
        cascade="all, delete-orphan",
    )
    carts: Mapped[list["Cart"]] = relationship(back_populates="restaurant")
    orders: Mapped[list["Order"]] = relationship(back_populates="restaurant")


class Dish(TimestampMixin, Base):
    """Menu dish entity preserving original dataset IDs (D0001-D3000) and values.

    Note: The source dataset contains duplicate dish names within the same restaurant
    (with distinct IDs/prices/prep times), so (restaurant_id, name) is not unique.
    """

    __tablename__ = "dishes"
    __table_args__ = (
        Index("ix_dishes_restaurant_diet", "restaurant_id", "veg_type", "jain_friendly"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    veg_type: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    # Observed source dataset values span 0 to 5 (README mentions 1 to 5).
    spice_level: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    allergens: Mapped[list[str]] = mapped_column(JSONListType, default=list, nullable=False)
    price: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, index=True, nullable=False)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="dishes")
    cart_items: Mapped[list["CartItem"]] = relationship(back_populates="dish")
    order_items: Mapped[list["OrderItem"]] = relationship(back_populates="dish")
