"""Idempotent database seeder for the Twiggy Genie restaurant and dish dataset.

Usage (from backend/):
    python -m scripts.seed_database
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

# Allow running directly as `python scripts/seed_database.py` from backend/.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import SEED_DATA_DIR
from app.core.database import SessionLocal
from app.models import Dish, Restaurant

EXPECTED_RESTAURANT_FILES = ("restaurants.json", "restaurants.csv")
EXPECTED_DISH_FILES = ("dishes.json", "dishes.csv")
ALL_SEED_FILES = (
    "restaurants.json",
    "restaurants.csv",
    "dishes.json",
    "dishes.csv",
    "intents.json",
    "README.md",
)


class RestaurantSeedSchema(BaseModel):
    """Strict validation schema matching restaurants.json without altering values."""

    id: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=150)
    city: str = Field(min_length=1, max_length=64)
    cuisine: str = Field(min_length=1, max_length=64)
    description: str
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    rating: float = Field(ge=0.0, le=5.0)
    open_hours: str = Field(min_length=1, max_length=32)
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishSeedSchema(BaseModel):
    """Strict validation schema matching dishes.json without altering values.

    Note: The actual dataset contains spice_level values from 0 to 5
    (even though the dataset README documents 1 to 5).
    """

    id: str = Field(min_length=1, max_length=16)
    restaurant_id: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=200)
    veg_type: str = Field(min_length=1, max_length=16)
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int = Field(ge=0)
    prep_minutes: int = Field(ge=0)
    rating: float = Field(ge=0.0, le=5.0)


@dataclass
class SeedStats:
    """Import and validation summary statistics."""

    restaurants_read: int = 0
    restaurants_inserted: int = 0
    restaurants_skipped_existing: int = 0
    restaurants_malformed: int = 0

    dishes_read: int = 0
    dishes_inserted: int = 0
    dishes_skipped_existing: int = 0
    dishes_malformed: int = 0
    dishes_orphan_restaurant: int = 0

    csv_restaurant_mismatches: int = 0
    csv_dish_mismatches: int = 0
    errors: list[str] = field(default_factory=list)


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON list in {path.name}, got {type(data).__name__}.")
    return data


def _load_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _parse_bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    raise ValueError(f"Invalid boolean string: {value!r}")


def compare_restaurants_json_csv(
    json_records: list[dict[str, Any]],
    csv_rows: list[dict[str, str]],
) -> int:
    """Return number of value-level mismatches between restaurants.json and restaurants.csv."""
    json_by_id = {str(r["id"]): r for r in json_records if isinstance(r, dict) and "id" in r}
    csv_by_id = {row["id"]: row for row in csv_rows if "id" in row}

    mismatches = len(set(json_by_id) ^ set(csv_by_id))
    for rid in set(json_by_id) & set(csv_by_id):
        j = json_by_id[rid]
        c = csv_by_id[rid]
        for key in ("name", "city", "cuisine", "description", "open_hours"):
            if str(j[key]) != c.get(key):
                mismatches += 1
        for key in ("lat", "lng", "rating"):
            if float(j[key]) != float(c[key]):
                mismatches += 1
        if int(j["price_band"]) != int(c["price_band"]):
            mismatches += 1
        if bool(j["is_open"]) != _parse_bool(c["is_open"]):
            mismatches += 1
    return mismatches


def compare_dishes_json_csv(
    json_records: list[dict[str, Any]],
    csv_rows: list[dict[str, str]],
) -> int:
    """Return number of value-level mismatches between dishes.json and dishes.csv."""
    json_by_id = {str(d["id"]): d for d in json_records if isinstance(d, dict) and "id" in d}
    csv_by_id = {row["id"]: row for row in csv_rows if "id" in row}

    mismatches = len(set(json_by_id) ^ set(csv_by_id))
    for did in set(json_by_id) & set(csv_by_id):
        j = json_by_id[did]
        c = csv_by_id[did]
        for key in ("restaurant_id", "name", "veg_type"):
            if str(j[key]) != c.get(key):
                mismatches += 1
        for key in ("spice_level", "price", "prep_minutes"):
            if int(j[key]) != int(c[key]):
                mismatches += 1
        if float(j["rating"]) != float(c["rating"]):
            mismatches += 1
        if bool(j["jain_friendly"]) != _parse_bool(c["jain_friendly"]):
            mismatches += 1
        csv_allergens = [a for a in c.get("allergens", "").split(";") if a]
        if list(j["allergens"]) != csv_allergens:
            mismatches += 1
    return mismatches


def seed_database(
    session: Session,
    seed_dir: Path = SEED_DATA_DIR,
    *,
    validate_csv: bool = True,
    strict: bool = True,
) -> SeedStats:
    """Validate and idempotently seed restaurants and dishes inside a transaction.

    JSON files are the canonical import source. CSV files are validated against
    JSON for consistency rather than imported separately.
    """
    stats = SeedStats()

    restaurants_json_path = seed_dir / "restaurants.json"
    restaurants_csv_path = seed_dir / "restaurants.csv"
    dishes_json_path = seed_dir / "dishes.json"
    dishes_csv_path = seed_dir / "dishes.csv"

    required_paths = [restaurants_json_path, dishes_json_path]
    if validate_csv:
        required_paths.extend([restaurants_csv_path, dishes_csv_path])

    for path in required_paths:
        if not path.is_file():
            raise FileNotFoundError(f"Required seed file missing: {path}")

    raw_restaurants = _load_json_list(restaurants_json_path)
    raw_dishes = _load_json_list(dishes_json_path)
    stats.restaurants_read = len(raw_restaurants)
    stats.dishes_read = len(raw_dishes)

    if validate_csv:
        csv_restaurants = _load_csv_rows(restaurants_csv_path)
        csv_dishes = _load_csv_rows(dishes_csv_path)
        stats.csv_restaurant_mismatches = compare_restaurants_json_csv(
            raw_restaurants, csv_restaurants
        )
        stats.csv_dish_mismatches = compare_dishes_json_csv(raw_dishes, csv_dishes)
        if strict and (stats.csv_restaurant_mismatches or stats.csv_dish_mismatches):
            raise ValueError(
                "JSON/CSV consistency validation failed: "
                f"restaurants={stats.csv_restaurant_mismatches}, "
                f"dishes={stats.csv_dish_mismatches}"
            )

    # Validate restaurant records before opening write operations.
    valid_restaurants: list[RestaurantSeedSchema] = []
    seen_restaurant_ids: set[str] = set()
    for idx, record in enumerate(raw_restaurants):
        try:
            parsed = RestaurantSeedSchema.model_validate(record)
        except ValidationError as exc:
            stats.restaurants_malformed += 1
            stats.errors.append(f"Restaurant[{idx}] malformed: {exc.errors()[0]['msg']}")
            continue
        if parsed.id in seen_restaurant_ids:
            stats.restaurants_malformed += 1
            stats.errors.append(f"Restaurant[{idx}] duplicate id in source JSON: {parsed.id}")
            continue
        seen_restaurant_ids.add(parsed.id)
        valid_restaurants.append(parsed)

    # Validate dish records before opening write operations.
    valid_dishes: list[DishSeedSchema] = []
    seen_dish_ids: set[str] = set()
    for idx, record in enumerate(raw_dishes):
        try:
            parsed = DishSeedSchema.model_validate(record)
        except ValidationError as exc:
            stats.dishes_malformed += 1
            stats.errors.append(f"Dish[{idx}] malformed: {exc.errors()[0]['msg']}")
            continue
        if parsed.id in seen_dish_ids:
            stats.dishes_malformed += 1
            stats.errors.append(f"Dish[{idx}] duplicate id in source JSON: {parsed.id}")
            continue
        seen_dish_ids.add(parsed.id)
        valid_dishes.append(parsed)

    if strict and (stats.restaurants_malformed or stats.dishes_malformed):
        raise ValueError(
            "Seed data validation failed with malformed records: "
            f"restaurants={stats.restaurants_malformed}, dishes={stats.dishes_malformed}"
        )

    try:
        # Step 1: Insert restaurants first (preserving original IDs and verbatim descriptions).
        existing_restaurant_ids = set(session.scalars(select(Restaurant.id)).all())
        new_restaurants: list[Restaurant] = []
        for item in valid_restaurants:
            if item.id in existing_restaurant_ids:
                stats.restaurants_skipped_existing += 1
                continue
            new_restaurants.append(Restaurant(**item.model_dump()))
            existing_restaurant_ids.add(item.id)
        if new_restaurants:
            session.add_all(new_restaurants)
            session.flush()
            stats.restaurants_inserted = len(new_restaurants)

        # Step 2: Insert dishes after restaurants, enforcing foreign-key membership.
        existing_dish_ids = set(session.scalars(select(Dish.id)).all())
        new_dishes: list[Dish] = []
        for item in valid_dishes:
            if item.restaurant_id not in existing_restaurant_ids:
                stats.dishes_orphan_restaurant += 1
                stats.errors.append(
                    f"Dish {item.id} references unknown restaurant_id {item.restaurant_id}"
                )
                continue
            if item.id in existing_dish_ids:
                stats.dishes_skipped_existing += 1
                continue
            new_dishes.append(Dish(**item.model_dump()))
            existing_dish_ids.add(item.id)

        if strict and stats.dishes_orphan_restaurant:
            raise ValueError(
                f"Found {stats.dishes_orphan_restaurant} dish record(s) with missing restaurants."
            )

        if new_dishes:
            session.add_all(new_dishes)
            stats.dishes_inserted = len(new_dishes)

        session.commit()
    except Exception:
        session.rollback()
        raise

    return stats


def _print_stats(stats: SeedStats) -> None:
    print("Twiggy Genie Database Seed Report")
    print("---------------------------------")
    print(f"Restaurants read:             {stats.restaurants_read}")
    print(f"Restaurants inserted:         {stats.restaurants_inserted}")
    print(f"Restaurants skipped existing: {stats.restaurants_skipped_existing}")
    print(f"Restaurants malformed:        {stats.restaurants_malformed}")
    print(f"Dishes read:                  {stats.dishes_read}")
    print(f"Dishes inserted:              {stats.dishes_inserted}")
    print(f"Dishes skipped existing:      {stats.dishes_skipped_existing}")
    print(f"Dishes malformed:             {stats.dishes_malformed}")
    print(f"Dishes orphan restaurant:     {stats.dishes_orphan_restaurant}")
    print(f"CSV restaurant mismatches:    {stats.csv_restaurant_mismatches}")
    print(f"CSV dish mismatches:          {stats.csv_dish_mismatches}")
    if stats.errors:
        print("Errors:")
        for err in stats.errors[:20]:
            print(f"  - {err}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie PostgreSQL database.")
    parser.add_argument(
        "--seed-dir",
        type=Path,
        default=SEED_DATA_DIR,
        help="Path to directory containing restaurants.json and dishes.json",
    )
    parser.add_argument(
        "--skip-csv-check",
        action="store_true",
        help="Skip JSON vs CSV consistency validation before import",
    )
    parser.add_argument(
        "--allow-malformed",
        action="store_true",
        help="Skip malformed/orphan records instead of aborting the transaction",
    )
    args = parser.parse_args()

    with SessionLocal() as session:
        stats = seed_database(
            session,
            seed_dir=args.seed_dir,
            validate_csv=not args.skip_csv_check,
            strict=not args.allow_malformed,
        )
    _print_stats(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
