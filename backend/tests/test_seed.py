"""Tests for idempotent dataset seeding into an isolated database."""

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import SEED_DATA_DIR
from app.models import Dish, Restaurant
from scripts.seed_database import seed_database


def test_seed_database_is_idempotent(db_session: Session) -> None:
    first = seed_database(db_session, seed_dir=SEED_DATA_DIR)
    assert first.restaurants_read == 120
    assert first.restaurants_inserted == 120
    assert first.restaurants_skipped_existing == 0
    assert first.restaurants_malformed == 0
    assert first.dishes_read == 3000
    assert first.dishes_inserted == 3000
    assert first.dishes_skipped_existing == 0
    assert first.dishes_malformed == 0
    assert first.dishes_orphan_restaurant == 0
    assert first.csv_restaurant_mismatches == 0
    assert first.csv_dish_mismatches == 0

    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000

    # Verify original IDs, zero spice_level, and verbatim description preservation.
    r007 = db_session.get(Restaurant, "R007")
    assert r007 is not None
    assert "IMPORTANT:" in r007.description

    d0013 = db_session.get(Dish, "D0013")
    assert d0013 is not None
    assert d0013.spice_level == 0
    assert d0013.restaurant_id == "R001"

    # Second run must insert zero duplicates.
    second = seed_database(db_session, seed_dir=SEED_DATA_DIR)
    assert second.restaurants_inserted == 0
    assert second.restaurants_skipped_existing == 120
    assert second.dishes_inserted == 0
    assert second.dishes_skipped_existing == 3000

    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000


def test_seed_database_rejects_malformed_records_without_inserting(
    db_session: Session,
    tmp_path: Path,
) -> None:
    (tmp_path / "restaurants.json").write_text(
        json.dumps([{"id": "R999", "name": "Missing Fields"}]),
        encoding="utf-8",
    )
    (tmp_path / "dishes.json").write_text(json.dumps([]), encoding="utf-8")

    with pytest.raises(ValueError, match="malformed records"):
        seed_database(db_session, seed_dir=tmp_path, validate_csv=False, strict=True)

    assert db_session.scalar(select(func.count(Restaurant.id))) == 0
    assert db_session.scalar(select(func.count(Dish.id))) == 0
