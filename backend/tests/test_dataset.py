"""Tests validating the raw dataset files in backend/data/seed/."""

from collections import Counter
import csv
import json

from app.core.config import SEED_DATA_DIR
from scripts.seed_database import (
    ALL_SEED_FILES,
    compare_dishes_json_csv,
    compare_restaurants_json_csv,
)

EXPECTED_CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}


def _load_json(filename: str) -> list[dict]:
    with (SEED_DATA_DIR / filename).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _load_csv(filename: str) -> list[dict[str, str]]:
    with (SEED_DATA_DIR / filename).open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_all_seed_files_exist() -> None:
    for filename in ALL_SEED_FILES:
        path = SEED_DATA_DIR / filename
        assert path.is_file(), f"Missing seed file: {path}"


def test_restaurant_counts_and_unique_ids() -> None:
    restaurants = _load_json("restaurants.json")
    assert len(restaurants) == 120
    ids = [r["id"] for r in restaurants]
    assert len(set(ids)) == 120
    assert {r["city"] for r in restaurants} == EXPECTED_CITIES


def test_dish_counts_unique_ids_and_relationships() -> None:
    restaurants = _load_json("restaurants.json")
    dishes = _load_json("dishes.json")
    restaurant_ids = {r["id"] for r in restaurants}

    assert len(dishes) == 3000
    dish_ids = [d["id"] for d in dishes]
    assert len(set(dish_ids)) == 3000

    assert all(d["restaurant_id"] in restaurant_ids for d in dishes)
    dishes_per_restaurant = Counter(d["restaurant_id"] for d in dishes)
    assert len(dishes_per_restaurant) == 120
    assert all(count == 25 for count in dishes_per_restaurant.values())


def test_json_csv_consistency() -> None:
    r_json = _load_json("restaurants.json")
    r_csv = _load_csv("restaurants.csv")
    d_json = _load_json("dishes.json")
    d_csv = _load_csv("dishes.csv")

    assert compare_restaurants_json_csv(r_json, r_csv) == 0
    assert compare_dishes_json_csv(d_json, d_csv) == 0
