"""Tests for restaurant discovery, menu filtering, and delivery ETA endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import SEED_DATA_DIR
from app.services.eta_service import calculate_travel_minutes, haversine_distance_km
from scripts.seed_database import seed_database


@pytest.fixture()
def seeded_app(test_app, db_session: Session):
    seed_database(db_session, seed_dir=SEED_DATA_DIR)
    return test_app


def _create_user_headers(
    client: TestClient,
    email: str,
    *,
    lat: float | None = None,
    lng: float | None = None,
) -> dict[str, str]:
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": "ETA Tester"},
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
    if lat is not None and lng is not None:
        prof = client.patch(
            "/profile",
            json={"delivery_lat": lat, "delivery_lng": lng},
            headers=headers,
        )
        assert prof.status_code == 200
    return headers


def test_restaurant_search_and_filters(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        # All restaurants
        all_res = client.get("/restaurants?limit=200")
        assert all_res.status_code == 200
        assert all_res.json()["total"] == 120
        assert len(all_res.json()["items"]) == 120

        # Filter by city (case-insensitive)
        blr = client.get("/restaurants?city=bengaluru")
        assert blr.status_code == 200
        assert blr.json()["total"] == 20
        assert all(r["city"] == "Bengaluru" for r in blr.json()["items"])

        # Filter by cuisine and min_rating
        filtered = client.get("/restaurants?city=Bengaluru&cuisine=South%20Indian&min_rating=4.0")
        assert filtered.status_code == 200
        assert filtered.json()["total"] >= 1
        assert all(
            r["city"] == "Bengaluru" and r["cuisine"] == "South Indian" and r["rating"] >= 4.0
            for r in filtered.json()["items"]
        )

        # Filter closed restaurants (R013 is closed in the real dataset)
        closed = client.get("/restaurants?is_open=false")
        assert closed.status_code == 200
        assert closed.json()["total"] == 9
        closed_ids = {r["id"] for r in closed.json()["items"]}
        assert "R013" in closed_ids

        # Search by name
        search = client.get("/restaurants?search=Chaat%20Hub%201")
        assert search.status_code == 200
        assert any(r["id"] == "R001" for r in search.json()["items"])

        # Single restaurant detail & 404
        r001 = client.get("/restaurants/R001")
        assert r001.status_code == 200
        assert r001.json()["id"] == "R001"
        assert r001.json()["is_open"] is True
        assert client.get("/restaurants/R999").status_code == 404


def test_menu_retrieval_filters_and_dataset_nuances(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        # Full menu for R001 (25 dishes, includes duplicate names D0003 & D0004 "Rava Upma")
        menu = client.get("/restaurants/R001/menu")
        assert menu.status_code == 200
        body = menu.json()
        assert body["restaurant_id"] == "R001"
        assert body["total"] == 25
        names = [d["name"] for d in body["items"]]
        assert names.count("Rava Upma") >= 2

        # Respect spice_level = 0 (D0013 has spice_level=0)
        mild = client.get("/restaurants/R001/menu?min_spice_level=0&max_spice_level=0")
        assert mild.status_code == 200
        assert mild.json()["total"] >= 1
        assert all(d["spice_level"] == 0 for d in mild.json()["items"])
        assert any(d["id"] == "D0013" for d in mild.json()["items"])

        # Filter veg_type and jain_friendly
        jain = client.get("/restaurants/R001/menu?veg_type=veg&jain_friendly=true")
        assert jain.status_code == 200
        assert jain.json()["total"] >= 1
        assert all(d["veg_type"] == "veg" and d["jain_friendly"] is True for d in jain.json()["items"])

        # Exclude allergens (both repeated query params and comma-separated)
        no_gluten_peanut = client.get(
            "/restaurants/R001/menu?exclude_allergens=gluten&exclude_allergens=peanut"
        )
        assert no_gluten_peanut.status_code == 200
        for dish in no_gluten_peanut.json()["items"]:
            assert "gluten" not in dish["allergens"]
            assert "peanut" not in dish["allergens"]

        comma_res = client.get("/restaurants/R001/menu?exclude_allergens=gluten,peanut")
        assert comma_res.status_code == 200
        assert [d["id"] for d in comma_res.json()["items"]] == [
            d["id"] for d in no_gluten_peanut.json()["items"]
        ]

        # Price range filter
        priced = client.get("/restaurants/R001/menu?min_price=250&max_price=300")
        assert priced.status_code == 200
        assert all(250 <= d["price"] <= 300 for d in priced.json()["items"])

        # Invalid filter ranges
        assert client.get("/restaurants/R001/menu?min_spice_level=4&max_spice_level=2").status_code == 422
        assert client.get("/restaurants/R001/menu?min_price=400&max_price=200").status_code == 422
        assert client.get("/restaurants/R001/menu?max_spice_level=6").status_code == 422
        assert client.get("/restaurants/R999/menu").status_code == 404


def test_delivery_eta_calculation_and_missing_coordinates(seeded_app) -> None:
    # Unit check on math helpers
    dist_zero = haversine_distance_km(12.9716, 77.5946, 12.9716, 77.5946)
    assert dist_zero == pytest.approx(0.0, abs=1e-6)
    assert calculate_travel_minutes(0.0) == 5
    assert calculate_travel_minutes(5.0) == 15

    with TestClient(seeded_app) as client:
        # Unauthenticated rejected
        assert client.get("/restaurants/R001/eta").status_code == 401

        # Missing profile coordinates handled safely
        no_coords_headers = _create_user_headers(client, "nocoords@example.com")
        missing = client.get("/restaurants/R001/eta?dish_id=D0001", headers=no_coords_headers)
        assert missing.status_code == 200
        m_body = missing.json()
        assert m_body["coordinates_available"] is False
        assert m_body["distance_km"] is None
        assert m_body["travel_minutes"] is None
        assert m_body["estimated_eta_minutes"] is None
        assert m_body["prep_minutes"] == 10

        # Profile coordinates calculate real distance + prep_minutes
        coords_headers = _create_user_headers(
            client,
            "coords@example.com",
            lat=12.9716,
            lng=77.5946,
        )
        eta_res = client.get("/restaurants/R001/eta?dish_id=D0001", headers=coords_headers)
        assert eta_res.status_code == 200
        e_body = eta_res.json()
        assert e_body["coordinates_available"] is True
        assert e_body["prep_minutes"] == 10
        assert e_body["distance_km"] > 0
        assert e_body["travel_minutes"] >= 5
        assert e_body["estimated_eta_minutes"] == e_body["prep_minutes"] + e_body["travel_minutes"]

        # Query parameter override works even when profile has no coords
        override = client.get(
            "/restaurants/R001/eta?lat=13.04221&lng=77.61355&dish_id=D0001",
            headers=no_coords_headers,
        )
        assert override.status_code == 200
        assert override.json()["distance_km"] == 0.0
        assert override.json()["travel_minutes"] == 5
        assert override.json()["estimated_eta_minutes"] == 15

        # Half coordinate pair rejected
        assert client.get("/restaurants/R001/eta?lat=12.97", headers=no_coords_headers).status_code == 422
        # Dish belonging to wrong restaurant rejected
        assert client.get("/restaurants/R002/eta?dish_id=D0001", headers=coords_headers).status_code == 404
        # Unknown restaurant rejected
        assert client.get("/restaurants/R999/eta", headers=coords_headers).status_code == 404


def test_restaurant_veg_type_price_band_max_eta_and_pagination(
    seeded_app, db_session: Session
) -> None:
    from app.models import Dish, Restaurant
    from app.services.eta_service import build_delivery_eta

    # Insert one strictly pure-veg restaurant with two veg dishes so veg_type='veg' is verified positively.
    pure_veg = Restaurant(
        id="R900",
        name="Pure Sattvik Kitchen",
        city="Bengaluru",
        cuisine="South Indian",
        description="Strictly vegetarian test restaurant.",
        lat=12.9716,
        lng=77.5946,
        rating=4.8,
        open_hours="08:00-22:00",
        is_open=True,
        price_band=1,
    )
    db_session.add(pure_veg)
    db_session.add_all(
        [
            Dish(
                id="D9001",
                restaurant_id="R900",
                name="Plain Dosa",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=120,
                prep_minutes=10,
                rating=4.7,
            ),
            Dish(
                id="D9002",
                restaurant_id="R900",
                name="Idli Plate",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=90,
                prep_minutes=10,
                rating=4.6,
            ),
        ]
    )
    db_session.commit()

    with TestClient(seeded_app) as client:
        # Backward compatibility: no new filters returns all 121 restaurants (120 seed + R900).
        all_res = client.get("/restaurants?limit=200")
        assert all_res.status_code == 200
        assert all_res.json()["total"] == 121

        # Strict veg_type='veg': ONLY R900 (never falsely classifies mixed-menu seed restaurants).
        veg_res = client.get("/restaurants?veg_type=veg&limit=200")
        assert veg_res.status_code == 200
        assert veg_res.json()["total"] == 1
        assert [r["id"] for r in veg_res.json()["items"]] == ["R900"]

        # veg_type='egg': 13 egg+veg (no-nonveg) seed restaurants.
        egg_res = client.get("/restaurants?veg_type=egg&limit=200")
        assert egg_res.status_code == 200
        assert egg_res.json()["total"] == 13

        # veg_type='nonveg': 107 nonveg-serving seed restaurants (78 + 29).
        nonveg_res = client.get("/restaurants?veg_type=nonveg&limit=200")
        assert nonveg_res.status_code == 200
        assert nonveg_res.json()["total"] == 107

        # Invalid veg_type rejected with 422.
        assert client.get("/restaurants?veg_type=vegan").status_code == 422

        # Supported price bands: 1 (29 + R900 = 30), 2 (56), 3 (35).
        for pb, expected_total in ((1, 30), (2, 56), (3, 35)):
            pb_res = client.get(f"/restaurants?price_band={pb}&limit=200")
            assert pb_res.status_code == 200
            assert pb_res.json()["total"] == expected_total
            assert all(r["price_band"] == pb for r in pb_res.json()["items"])

        # Invalid price bands rejected with 422.
        assert client.get("/restaurants?price_band=0").status_code == 422
        assert client.get("/restaurants?price_band=4").status_code == 422
        assert client.get("/restaurants?price_band=cheap").status_code == 422

        # Invalid max_eta rejected with 422.
        assert client.get("/restaurants?max_eta=0").status_code == 422
        assert client.get("/restaurants?max_eta=-10").status_code == 422

        # Malformed Authorization header still returns 401 on optional-auth route.
        assert (
            client.get(
                "/restaurants?max_eta=30",
                headers={"Authorization": "Bearer invalid-token"},
            ).status_code
            == 401
        )

        # Missing coordinates + max_eta MUST fail strictly with HTTP 422 (no lower-bound fallback).
        no_coords_headers = _create_user_headers(client, "fallback-eta@example.com")
        missing_eta = client.get("/restaurants?max_eta=20", headers=no_coords_headers)
        assert missing_eta.status_code == 422
        assert "coordinates" in missing_eta.json()["detail"].lower()

        # Unauthenticated max_eta (also no delivery coordinates) returns HTTP 422.
        unauth_eta = client.get("/restaurants?max_eta=20")
        assert unauth_eta.status_code == 422
        assert "coordinates" in unauth_eta.json()["detail"].lower()

        # Search WITHOUT max_eta still works normally when coordinates are missing.
        no_eta_ok = client.get("/restaurants?city=Bengaluru&limit=200", headers=no_coords_headers)
        assert no_eta_ok.status_code == 200
        assert no_eta_ok.json()["total"] == 21

        from sqlalchemy import func, select

        # With coordinates: R900 at exact user location (12.9716, 77.5946) -> 10 + 5 = 15 min.
        coords_headers = _create_user_headers(
            client,
            "with-coords-eta@example.com",
            lat=12.9716,
            lng=77.5946,
        )
        eta_res = client.get(
            "/restaurants?city=Bengaluru&max_eta=25&limit=200",
            headers=coords_headers,
        )
        assert eta_res.status_code == 200
        eta_ids = [r["id"] for r in eta_res.json()["items"]]
        assert "R900" in eta_ids
        for row in eta_res.json()["items"]:
            avg_p = round(
                float(
                    db_session.scalar(
                        select(func.avg(Dish.prep_minutes)).where(Dish.restaurant_id == row["id"])
                    )
                )
            )
            check = build_delivery_eta(
                restaurant_id=row["id"],
                restaurant_lat=row["lat"],
                restaurant_lng=row["lng"],
                prep_minutes=avg_p,
                prep_minutes_basis="restaurant_avg",
                delivery_lat=12.9716,
                delivery_lng=77.5946,
            )
            assert check.estimated_eta_minutes is not None and check.estimated_eta_minutes <= 25

        # Combined filters + pagination: filtering happens before offset/limit, total remains exact.
        full = client.get(
            "/restaurants?city=Bengaluru&is_open=true&price_band=2&veg_type=nonveg&limit=200",
            headers=coords_headers,
        ).json()
        page1 = client.get(
            "/restaurants?city=Bengaluru&is_open=true&price_band=2&veg_type=nonveg&limit=2&offset=0",
            headers=coords_headers,
        ).json()
        page2 = client.get(
            "/restaurants?city=Bengaluru&is_open=true&price_band=2&veg_type=nonveg&limit=2&offset=2",
            headers=coords_headers,
        ).json()
        assert full["total"] >= 4
        assert page1["total"] == full["total"]
        assert page2["total"] == full["total"]
        assert len(page1["items"]) == 2
        assert len(page2["items"]) == 2
        assert [r["id"] for r in page1["items"]] == [r["id"] for r in full["items"][:2]]
        assert [r["id"] for r in page2["items"]] == [r["id"] for r in full["items"][2:4]]


@pytest.mark.parametrize(
    ("alias", "canonical"),
    [
        ("peanuts", "peanut"),
        ("tree nuts", "tree_nut"),
        ("eggs", "egg"),
        ("milk", "dairy"),
        ("wheat", "gluten"),
        ("soya", "soy"),
    ],
)
def test_menu_allergen_alias_normalization_matches_canonical_exclusion(
    seeded_app, alias: str, canonical: str
) -> None:
    with TestClient(seeded_app) as client:
        full_menu = client.get("/restaurants/R001/menu?limit=100").json()["items"]
        canon_res = client.get("/restaurants/R001/menu", params={"exclude_allergens": canonical, "limit": 100})
        alias_res = client.get("/restaurants/R001/menu", params={"exclude_allergens": alias, "limit": 100})
        upper_res = client.get("/restaurants/R001/menu", params={"exclude_allergens": f"  {alias.upper()}  ", "limit": 100})

        assert canon_res.status_code == 200
        assert alias_res.status_code == 200
        assert upper_res.status_code == 200

        canon_ids = [d["id"] for d in canon_res.json()["items"]]
        assert [d["id"] for d in alias_res.json()["items"]] == canon_ids
        assert [d["id"] for d in upper_res.json()["items"]] == canon_ids
        assert all(canonical not in d["allergens"] for d in alias_res.json()["items"])
        # Confirm dish(es) actually existed or filter is strictly non-expanding.
        assert len(canon_ids) <= len(full_menu)
