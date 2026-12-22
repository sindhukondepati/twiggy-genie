"""SQLAlchemy declarative base and shared column helpers."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def generate_uuid() -> str:
    """Return a UUID4 string primary key."""
    return str(uuid.uuid4())


# Use native JSONB on PostgreSQL and standard JSON on other dialects (e.g., SQLite in isolated tests).
JSONListType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Declarative base for all Twiggy Genie ORM models."""


class TimestampMixin:
    """Reusable creation and update timestamps."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
