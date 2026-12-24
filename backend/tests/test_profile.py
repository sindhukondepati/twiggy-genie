"""Positive, negative, authentication, and authorization tests for profile endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def _create_user_and_headers(client: TestClient, email: str, full_name: str) -> tuple[str, dict[str, str]]:
    res = client.post(
        "/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": full_name},
    )
    assert res.status_code == 201
    data = res.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_profile_requires_authentication(test_app) -> None:
    with TestClient(test_app) as client:
        assert client.get("/profile").status_code == 401
        assert client.put("/profile", json={}).status_code == 401
        assert client.patch("/profile", json={}).status_code == 401
        assert client.get("/users/some-id/profile").status_code == 401
        assert client.put("/users/some-id/profile", json={}).status_code == 401
        assert client.patch("/users/some-id/profile", json={}).status_code == 401


@pytest.mark.parametrize("diet", ["veg", "nonveg", "jain", "eggetarian"])
def test_profile_accepts_all_supported_diets(test_app, diet: str) -> None:
    with TestClient(test_app) as client:
        _, headers = _create_user_and_headers(client, f"{diet}@example.com", f"{diet} User")
        res = client.patch("/profile", json={"diet": diet}, headers=headers)
        assert res.status_code == 200
        assert res.json()["diet"] == diet


def test_profile_crud_put_and_patch(test_app) -> None:
    with TestClient(test_app) as client:
        user_id, headers = _create_user_and_headers(client, "priya@example.com", "Priya")

        # Initial empty profile created on signup
        initial = client.get("/profile", headers=headers)
        assert initial.status_code == 200
        assert initial.json()["user_id"] == user_id
        assert initial.json()["diet"] is None
        assert initial.json()["allergens"] == []

        # Full PUT update with allergen normalization & deduplication
        put_res = client.put(
            "/profile",
            json={
                "diet": "jain",
                "allergens": ["  Peanut ", "DAIRY", "peanut", "Shellfish"],
                "city": "  Mumbai  ",
                "default_budget": 500,
                "delivery_address": "  12 Marine Drive, Mumbai  ",
                "delivery_lat": 18.9438,
                "delivery_lng": 72.8231,
            },
            headers=headers,
        )
        assert put_res.status_code == 200
        data = put_res.json()
        assert data["diet"] == "jain"
        assert data["allergens"] == ["peanut", "dairy", "shellfish"]
        assert data["city"] == "Mumbai"
        assert data["default_budget"] == 500
        assert data["delivery_address"] == "12 Marine Drive, Mumbai"
        assert data["delivery_lat"] == 18.9438
        assert data["delivery_lng"] == 72.8231

        # Partial PATCH preserves unspecified fields
        patch_res = client.patch(
            "/profile",
            json={"default_budget": 750, "allergens": []},
            headers=headers,
        )
        assert patch_res.status_code == 200
        patched = patch_res.json()
        assert patched["default_budget"] == 750
        assert patched["allergens"] == []
        assert patched["diet"] == "jain"
        assert patched["city"] == "Mumbai"
        assert patched["delivery_lat"] == 18.9438

        # Clearing coordinates requires both null
        clear_coords = client.patch(
            "/profile",
            json={"delivery_lat": None, "delivery_lng": None},
            headers=headers,
        )
        assert clear_coords.status_code == 200
        assert clear_coords.json()["delivery_lat"] is None
        assert clear_coords.json()["delivery_lng"] is None


def test_profile_validation_rejects_invalid_inputs(test_app) -> None:
    with TestClient(test_app) as client:
        _, headers = _create_user_and_headers(client, "validator@example.com", "Validator")

        # Invalid diet value
        assert client.patch("/profile", json={"diet": "vegan"}, headers=headers).status_code == 422
        # Blank allergen entry
        assert client.patch("/profile", json={"allergens": ["peanut", "  "]}, headers=headers).status_code == 422
        # Null allergens explicitly disallowed on PATCH
        assert client.patch("/profile", json={"allergens": None}, headers=headers).status_code == 422
        # Non-positive budget
        assert client.patch("/profile", json={"default_budget": 0}, headers=headers).status_code == 422
        assert client.patch("/profile", json={"default_budget": -50}, headers=headers).status_code == 422
        # Out-of-range coordinates
        assert (
            client.put("/profile", json={"delivery_lat": 95.0, "delivery_lng": 77.5}, headers=headers).status_code
            == 422
        )
        assert (
            client.put("/profile", json={"delivery_lat": 12.9, "delivery_lng": 190.0}, headers=headers).status_code
            == 422
        )
        # Half coordinate pair on PUT and PATCH
        assert client.put("/profile", json={"delivery_lat": 12.9}, headers=headers).status_code == 422
        assert client.patch("/profile", json={"delivery_lng": 77.5}, headers=headers).status_code == 422
        # Extra forbidden field (cannot attempt user_id reassignment)
        assert (
            client.patch("/profile", json={"user_id": "another-user-id"}, headers=headers).status_code == 422
        )


def test_profile_user_isolation_and_authorization(test_app) -> None:
    with TestClient(test_app) as client:
        user_a_id, headers_a = _create_user_and_headers(client, "usera@example.com", "User A")
        user_b_id, headers_b = _create_user_and_headers(client, "userb@example.com", "User B")

        # Update A and B separately
        assert (
            client.patch(
                "/profile",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "default_budget": 300},
                headers=headers_a,
            ).status_code
            == 200
        )
        assert (
            client.patch(
                "/profile",
                json={"diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai", "default_budget": 900},
                headers=headers_b,
            ).status_code
            == 200
        )

        # User A can access own /users/{user_a_id}/profile
        own_get = client.get(f"/users/{user_a_id}/profile", headers=headers_a)
        assert own_get.status_code == 200
        assert own_get.json()["diet"] == "veg"

        own_patch = client.patch(
            f"/users/{user_a_id}/profile",
            json={"default_budget": 350},
            headers=headers_a,
        )
        assert own_patch.status_code == 200
        assert own_patch.json()["default_budget"] == 350

        # User A CANNOT read, replace, or patch User B's profile
        assert client.get(f"/users/{user_b_id}/profile", headers=headers_a).status_code == 403
        assert (
            client.put(
                f"/users/{user_b_id}/profile",
                json={"diet": "jain", "allergens": []},
                headers=headers_a,
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/users/{user_b_id}/profile",
                json={"default_budget": 1},
                headers=headers_a,
            ).status_code
            == 403
        )

        # Non-existent target user_id also returns 403 (prevents user enumeration)
        assert client.get("/users/00000000-0000-0000-0000-000000000000/profile", headers=headers_a).status_code == 403

        # User B's profile remains unchanged
        b_profile = client.get("/profile", headers=headers_b).json()
        assert b_profile["diet"] == "nonveg"
        assert b_profile["allergens"] == ["shellfish"]
        assert b_profile["city"] == "Chennai"
        assert b_profile["default_budget"] == 900


def test_profile_allergen_alias_normalization_and_cart_blocking(test_app, db_session) -> None:
    from app.core.config import SEED_DATA_DIR
    from scripts.seed_database import seed_database

    seed_database(db_session, seed_dir=SEED_DATA_DIR)

    with TestClient(test_app) as client:
        _, headers = _create_user_and_headers(client, "alias@example.com", "Alias User")

        # PATCH with plural/synonym/mixed-case/extra-whitespace aliases + duplicates
        patch_res = client.patch(
            "/profile",
            json={
                "allergens": [
                    "  Peanuts ",
                    "milk",
                    "EGGS",
                    "tree   nuts",
                    "peanut",
                    "soya",
                    "Wheat",
                    "dairy",
                ]
            },
            headers=headers,
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["allergens"] == [
            "peanut",
            "dairy",
            "egg",
            "tree_nut",
            "soy",
            "gluten",
        ]

        # Exact P0 regression check: adding peanut-containing dish D0010 is blocked with HTTP 422
        add_res = client.post(
            "/cart/items",
            json={"dish_id": "D0010", "quantity": 1},
            headers=headers,
        )
        assert add_res.status_code == 422
        assert "peanut" in add_res.json()["detail"].lower()

        # PUT also normalizes aliases and deduplicates canonical values
        put_res = client.put(
            "/profile",
            json={"allergens": ["PEANUTS", "peanut", "milk", "eggs", "tree nuts"]},
            headers=headers,
        )
        assert put_res.status_code == 200
        assert put_res.json()["allergens"] == ["peanut", "dairy", "egg", "tree_nut"]
