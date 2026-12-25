"""Tests for order preview, placement, history, tracking lifecycle, and cancellation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import SEED_DATA_DIR
from app.models import Cart, Dish, Order, OrderConfirmation, Restaurant
from scripts.seed_database import seed_database


@pytest.fixture()
def seeded_app(test_app, db_session: Session):
    seed_database(db_session, seed_dir=SEED_DATA_DIR)
    return test_app


def _create_user_headers(
    client: TestClient,
    email: str,
    *,
    address: str = "42 MG Road, Bengaluru",
    lat: float = 12.9756,
    lng: float = 77.6066,
    diet: str | None = None,
    allergens: list[str] | None = None,
) -> dict[str, str]:
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": email.split("@")[0]},
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
    patch_body: dict[str, object] = {
        "delivery_address": address,
        "delivery_lat": lat,
        "delivery_lng": lng,
    }
    if diet is not None:
        patch_body["diet"] = diet
    if allergens is not None:
        patch_body["allergens"] = allergens
    assert client.patch("/profile", json=patch_body, headers=headers).status_code == 200
    return headers


def _add_to_cart_and_preview(
    client: TestClient,
    headers: dict[str, str],
    dish_id: str = "D0001",
    quantity: int = 2,
) -> dict:
    assert client.post("/cart/items", json={"dish_id": dish_id, "quantity": quantity}, headers=headers).status_code == 201
    preview = client.post("/orders/preview", headers=headers)
    assert preview.status_code == 200
    return preview.json()


def test_orders_require_authentication(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        assert client.post("/orders/preview").status_code == 401
        assert client.post("/orders", json={"confirmation_id": "abc"}).status_code == 401
        assert client.get("/orders").status_code == 401
        assert client.get("/orders/oid").status_code == 401
        assert client.get("/orders/oid/tracking").status_code == 401
        assert client.post("/orders/oid/status/advance").status_code == 401
        assert client.post("/orders/oid/cancel").status_code == 401


def test_preview_does_not_create_order_and_place_creates_immutable_snapshot(
    seeded_app, db_session: Session
) -> None:
    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "buyer@example.com")

        # Preview with empty cart fails
        assert client.post("/orders/preview", headers=headers).status_code == 422

        # Add D0001 (Mysore Masala Dosa, price 343) qty 2 -> 686
        preview = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=2)
        assert preview["confirmation_status"] == "pending"
        assert preview["total_amount"] == 686
        assert preview["delivery_address"] == "42 MG Road, Bengaluru"
        assert preview["eta"]["coordinates_available"] is True
        assert db_session.scalar(select(func.count(Order.id))) == 0

        # Client-submitted price/total on placement rejected
        tampered = client.post(
            "/orders",
            json={"confirmation_id": preview["confirmation_id"], "total_amount": 1},
            headers=headers,
        )
        assert tampered.status_code == 422

        # Place order
        placed_res = client.post(
            "/orders",
            json={"confirmation_id": preview["confirmation_id"], "notes": "  Less oil please  "},
            headers=headers,
        )
        assert placed_res.status_code == 201
        order = placed_res.json()
        assert order["status"] == "PLACED"
        assert order["total_amount"] == 686
        assert order["notes"] == "Less oil please"
        assert order["is_cancellable"] is True
        assert order["timestamps"]["placed_at"] is not None
        assert order["items"][0]["dish_name_snapshot"] == "Mysore Masala Dosa"
        assert order["items"][0]["unit_price"] == 343
        assert order["items"][0]["line_total"] == 686

        # Old cart is checked out; GET /cart starts a fresh empty active cart
        old_cart = db_session.get(Cart, preview["cart_id"])
        assert old_cart is not None and old_cart.status == "checked_out"
        new_cart = client.get("/cart", headers=headers).json()
        assert new_cart["id"] != preview["cart_id"]
        assert new_cart["items"] == []

        # Mutate dish name & price in DB -> placed order snapshot MUST remain unchanged
        dish = db_session.get(Dish, "D0001")
        assert dish is not None
        dish.name = "Renamed Dosa"
        dish.price = 999
        db_session.commit()

        refetched = client.get(f"/orders/{order['id']}", headers=headers).json()
        assert refetched["items"][0]["dish_name_snapshot"] == "Mysore Masala Dosa"
        assert refetched["items"][0]["unit_price"] == 343
        assert refetched["total_amount"] == 686

        # Duplicate placement with same confirmation fails with 409
        dup = client.post("/orders", json={"confirmation_id": preview["confirmation_id"]}, headers=headers)
        assert dup.status_code == 409
        assert db_session.scalar(select(func.count(Order.id))) == 1


def test_confirmation_validation_missing_expired_reused_foreign(
    seeded_app, db_session: Session
) -> None:
    with TestClient(seeded_app) as client:
        headers_a = _create_user_headers(client, "confa@example.com")
        headers_b = _create_user_headers(client, "confb@example.com")

        # Missing & unknown confirmation ID
        assert client.post("/orders", json={}, headers=headers_a).status_code == 422
        assert client.post("/orders", json={"confirmation_id": "nonexistent-id"}, headers=headers_a).status_code == 404

        # Foreign user cannot use User A's confirmation
        preview_a = _add_to_cart_and_preview(client, headers_a, dish_id="D0001", quantity=1)
        assert (
            client.post("/orders", json={"confirmation_id": preview_a["confirmation_id"]}, headers=headers_b).status_code
            == 403
        )

        # Expired confirmation rejected
        conf = db_session.get(OrderConfirmation, preview_a["confirmation_id"])
        assert conf is not None
        conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db_session.commit()

        expired = client.post(
            "/orders",
            json={"confirmation_id": preview_a["confirmation_id"]},
            headers=headers_a,
        )
        assert expired.status_code == 409
        db_session.refresh(conf)
        assert conf.status == "expired"

        # Price drift between preview and placement rejected with 409
        preview_drift = _add_to_cart_and_preview(client, headers_b, dish_id="D0001", quantity=1)
        dish = db_session.get(Dish, "D0001")
        assert dish is not None
        dish.price = 500
        db_session.commit()
        assert (
            client.post("/orders", json={"confirmation_id": preview_drift["confirmation_id"]}, headers=headers_b).status_code
            == 409
        )


def test_closed_restaurant_and_profile_violation_block_order(
    seeded_app, db_session: Session
) -> None:
    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "rules@example.com", allergens=["peanut"])
        preview = _add_to_cart_and_preview(client, headers, dish_id="D0003", quantity=1)

        # Updating profile to block gluten (present in D0003) rejects placement with 422
        assert client.patch("/profile", json={"allergens": ["peanut", "gluten"]}, headers=headers).status_code == 200
        assert (
            client.post("/orders", json={"confirmation_id": preview["confirmation_id"]}, headers=headers).status_code
            == 422
        )

        # Restore allergens, then close restaurant R001 -> placement and preview reject with 409
        assert client.patch("/profile", json={"allergens": ["peanut"]}, headers=headers).status_code == 200
        r001 = db_session.get(Restaurant, "R001")
        assert r001 is not None
        r001.is_open = False
        db_session.commit()

        assert (
            client.post("/orders", json={"confirmation_id": preview["confirmation_id"]}, headers=headers).status_code
            == 409
        )
        assert client.post("/orders/preview", headers=headers).status_code == 409


def test_order_history_ownership_and_tracking_lifecycle(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        headers_a = _create_user_headers(client, "tracka@example.com")
        headers_b = _create_user_headers(client, "trackb@example.com")

        preview_a = _add_to_cart_and_preview(client, headers_a, dish_id="D0001", quantity=1)
        order_a = client.post(
            "/orders", json={"confirmation_id": preview_a["confirmation_id"]}, headers=headers_a
        ).json()
        order_a_id = order_a["id"]

        # Ownership isolation across history, detail, tracking, advance, cancel
        assert client.get("/orders", headers=headers_a).json()[0]["id"] == order_a_id
        assert client.get("/orders", headers=headers_b).json() == []
        assert client.get(f"/orders/{order_a_id}", headers=headers_b).status_code == 403
        assert client.get(f"/orders/{order_a_id}/tracking", headers=headers_b).status_code == 403
        assert client.post(f"/orders/{order_a_id}/status/advance", headers=headers_b).status_code == 403
        assert client.post(f"/orders/{order_a_id}/cancel", headers=headers_b).status_code == 403
        assert client.get("/orders/00000000-0000-0000-0000-000000000000", headers=headers_a).status_code == 403

        # Skipping transition PLACED -> DELIVERED rejected
        assert (
            client.post(
                f"/orders/{order_a_id}/status/advance",
                json={"target_status": "DELIVERED"},
                headers=headers_a,
            ).status_code
            == 409
        )

        # Valid sequential transitions PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
        expected_steps = [
            ("ACCEPTED", "accepted_at"),
            ("PREPARING", "preparing_at"),
            ("OUT_FOR_DELIVERY", "out_for_delivery_at"),
            ("DELIVERED", "delivered_at"),
        ]
        for expected_status, ts_key in expected_steps:
            adv = client.post(f"/orders/{order_a_id}/status/advance", headers=headers_a)
            assert adv.status_code == 200
            body = adv.json()
            assert body["status"] == expected_status
            assert body["timestamps"][ts_key] is not None

        # Terminal DELIVERED cannot advance or cancel
        assert client.post(f"/orders/{order_a_id}/status/advance", headers=headers_a).status_code == 409
        assert client.post(f"/orders/{order_a_id}/cancel", headers=headers_a).status_code == 409

        # Backward transition rejected
        assert (
            client.post(
                f"/orders/{order_a_id}/status/advance",
                json={"target_status": "ACCEPTED"},
                headers=headers_a,
            ).status_code
            == 409
        )


def test_order_cancellation_rules(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "cancel@example.com")

        # Cancel in PLACED succeeds
        p1 = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=1)
        o1 = client.post("/orders", json={"confirmation_id": p1["confirmation_id"]}, headers=headers).json()
        c1 = client.post(
            f"/orders/{o1['id']}/cancel",
            json={"reason": "Ordered by mistake"},
            headers=headers,
        )
        assert c1.status_code == 200
        assert c1.json()["status"] == "CANCELLED"
        assert c1.json()["cancellation_reason"] == "Ordered by mistake"
        assert c1.json()["timestamps"]["cancelled_at"] is not None
        assert c1.json()["is_cancellable"] is False
        # Double cancel and advancing cancelled order rejected
        assert client.post(f"/orders/{o1['id']}/cancel", headers=headers).status_code == 409
        assert client.post(f"/orders/{o1['id']}/status/advance", headers=headers).status_code == 409

        # Cancel in ACCEPTED succeeds
        p2 = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=1)
        o2 = client.post("/orders", json={"confirmation_id": p2["confirmation_id"]}, headers=headers).json()
        assert client.post(f"/orders/{o2['id']}/status/advance", headers=headers).json()["status"] == "ACCEPTED"
        c2 = client.post(f"/orders/{o2['id']}/cancel", headers=headers)
        assert c2.status_code == 200
        assert c2.json()["status"] == "CANCELLED"

        # Cancel in PREPARING rejected
        p3 = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=1)
        o3 = client.post("/orders", json={"confirmation_id": p3["confirmation_id"]}, headers=headers).json()
        assert client.post(f"/orders/{o3['id']}/status/advance", headers=headers).json()["status"] == "ACCEPTED"
        assert client.post(f"/orders/{o3['id']}/status/advance", headers=headers).json()["status"] == "PREPARING"
        assert client.post(f"/orders/{o3['id']}/cancel", headers=headers).status_code == 409


def test_place_order_price_drift_does_not_commit_early_and_preserves_transaction(
    seeded_app, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify build_cart_response never commits inside place_order_from_confirmation."""
    from app.models import CartItem

    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "locksafe@example.com")
        preview = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=2)
        original_price = 343

        # Trigger price drift in DB after preview.
        dish = db_session.get(Dish, "D0001")
        assert dish is not None
        dish.price = 500
        db_session.commit()

        cart_item_before = db_session.scalar(
            select(CartItem).where(CartItem.cart_id == preview["cart_id"])
        )
        assert cart_item_before is not None
        assert cart_item_before.unit_price == original_price

        # Count commits/rollbacks strictly during POST /orders.
        commit_count = 0
        rollback_count = 0
        real_commit = db_session.commit
        real_rollback = db_session.rollback

        def _counting_commit() -> None:
            nonlocal commit_count
            commit_count += 1
            real_commit()

        def _counting_rollback() -> None:
            nonlocal rollback_count
            rollback_count += 1
            real_rollback()

        monkeypatch.setattr(db_session, "commit", _counting_commit)
        monkeypatch.setattr(db_session, "rollback", _counting_rollback)

        drift_res = client.post(
            "/orders",
            json={"confirmation_id": preview["confirmation_id"]},
            headers=headers,
        )
        assert drift_res.status_code == 409
        assert commit_count == 0
        assert rollback_count >= 1

        # Confirmation remains pending and cart_item.unit_price was rolled back (not committed early).
        monkeypatch.setattr(db_session, "commit", real_commit)
        monkeypatch.setattr(db_session, "rollback", real_rollback)
        conf = db_session.get(OrderConfirmation, preview["confirmation_id"])
        assert conf is not None and conf.status == "pending"
        db_session.expire_all()
        cart_item_after = db_session.scalar(
            select(CartItem).where(CartItem.cart_id == preview["cart_id"])
        )
        assert cart_item_after is not None
        assert cart_item_after.unit_price == original_price

        # Restore original price: the still-pending valid confirmation can place the order with 1 commit.
        dish = db_session.get(Dish, "D0001")
        assert dish is not None
        dish.price = original_price
        db_session.commit()

        success_commits = 0

        def _counting_success_commit() -> None:
            nonlocal success_commits
            success_commits += 1
            real_commit()

        monkeypatch.setattr(db_session, "commit", _counting_success_commit)
        placed = client.post(
            "/orders",
            json={"confirmation_id": preview["confirmation_id"]},
            headers=headers,
        )
        assert placed.status_code == 201
        assert placed.json()["total_amount"] == original_price * 2
        assert success_commits == 1


def test_high_value_order_requires_distinct_server_enforced_secondary_confirmation(
    seeded_app, db_session: Session
) -> None:
    """Orders > ₹2,000 cannot bypass secondary confirmation via direct REST POST /orders."""
    with TestClient(seeded_app) as client:
        headers_a = _create_user_headers(client, "hv_rest_a@example.com")
        headers_b = _create_user_headers(client, "hv_rest_b@example.com")

        # Normal order <= ₹2,000: secondary confirmation is rejected as not required, normal flow works.
        normal_preview = _add_to_cart_and_preview(client, headers_b, dish_id="D0001", quantity=2)
        assert normal_preview["requires_high_value_confirmation"] is False
        not_needed = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": normal_preview["confirmation_id"]},
            headers=headers_b,
        )
        assert not_needed.status_code == 409
        assert not_needed.json()["code"] == "HIGH_VALUE_CONFIRMATION_NOT_REQUIRED"
        assert (
            client.post(
                "/orders",
                json={"confirmation_id": normal_preview["confirmation_id"]},
                headers=headers_b,
            ).status_code
            == 201
        )

        # High-value order: 7 * 343 = ₹2,401 (> ₹2,000)
        hv_preview = _add_to_cart_and_preview(client, headers_a, dish_id="D0001", quantity=7)
        assert hv_preview["total_amount"] == 2401
        assert hv_preview["requires_high_value_confirmation"] is True
        conf_id = hv_preview["confirmation_id"]

        # 1. Direct POST /orders with only primary preview confirmation -> 409 HIGH_VALUE_CONFIRMATION_REQUIRED
        bypass = client.post("/orders", json={"confirmation_id": conf_id}, headers=headers_a)
        assert bypass.status_code == 409
        assert bypass.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        assert bypass.headers.get("X-Error-Code") == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        assert db_session.scalar(select(func.count(Order.id))) == 1  # only user B's normal order

        # 2. Reusing primary preview confirmation ID as secondary confirmation -> 409
        self_reuse = client.post(
            "/orders",
            json={"confirmation_id": conf_id, "high_value_confirmation_id": conf_id},
            headers=headers_a,
        )
        assert self_reuse.status_code == 409
        assert self_reuse.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        # 3. Mint distinct secondary confirmation (foreign user cannot mint for User A)
        assert (
            client.post(
                "/orders/confirm-high-value",
                json={"confirmation_id": conf_id},
                headers=headers_b,
            ).status_code
            == 403
        )
        hv_res_old = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": conf_id},
            headers=headers_a,
        )
        assert hv_res_old.status_code == 201
        hv_id_old = hv_res_old.json()["high_value_confirmation_id"]
        assert hv_id_old != conf_id

        # Minting a new secondary confirmation supersedes the older one
        hv_res = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": conf_id},
            headers=headers_a,
        )
        assert hv_res.status_code == 201
        hv_id = hv_res.json()["high_value_confirmation_id"]
        assert (
            client.post(
                "/orders",
                json={"confirmation_id": conf_id, "high_value_confirmation_id": hv_id_old},
                headers=headers_a,
            ).status_code
            == 409
        )

        # 4. Foreign user cannot use User A's secondary confirmation (mismatch/forbidden)
        assert (
            client.post(
                "/orders",
                json={"confirmation_id": conf_id, "high_value_confirmation_id": hv_id},
                headers=headers_b,
            ).status_code
            == 403
        )

        # 5. Price drift after secondary confirmation -> rejected safely (409)
        dish = db_session.get(Dish, "D0001")
        assert dish is not None
        dish.price = 400
        db_session.commit()
        assert (
            client.post(
                "/orders",
                json={"confirmation_id": conf_id, "high_value_confirmation_id": hv_id},
                headers=headers_a,
            ).status_code
            == 409
        )
        dish.price = 343
        db_session.commit()

        # 6. Expired secondary confirmation -> rejected (409 HIGH_VALUE_CONFIRMATION_EXPIRED)
        hv_row = db_session.get(OrderConfirmation, hv_id)
        assert hv_row is not None
        hv_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db_session.commit()
        exp_res = client.post(
            "/orders",
            json={"confirmation_id": conf_id, "high_value_confirmation_id": hv_id},
            headers=headers_a,
        )
        assert exp_res.status_code == 409
        assert exp_res.json()["code"] == "HIGH_VALUE_CONFIRMATION_EXPIRED"

        # 7. Fresh valid secondary confirmation succeeds (201) and marks both rows confirmed
        hv_fresh = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": conf_id},
            headers=headers_a,
        ).json()["high_value_confirmation_id"]
        placed = client.post(
            "/orders",
            json={"confirmation_id": conf_id, "high_value_confirmation_id": hv_fresh},
            headers=headers_a,
        )
        assert placed.status_code == 201
        assert placed.json()["total_amount"] == 2401

        db_session.expire_all()
        primary_after = db_session.get(OrderConfirmation, conf_id)
        hv_after = db_session.get(OrderConfirmation, hv_fresh)
        assert primary_after is not None and primary_after.status == "confirmed"
        assert hv_after is not None and hv_after.status == "confirmed"
        assert primary_after.order_id == placed.json()["id"]
        assert hv_after.order_id == placed.json()["id"]

        # 8. Reused secondary confirmation rejected
        reused = client.post(
            "/orders",
            json={"confirmation_id": conf_id, "high_value_confirmation_id": hv_fresh},
            headers=headers_a,
        )
        assert reused.status_code == 409


def test_high_value_secondary_confirmation_mismatch_rejected(seeded_app) -> None:
    """Secondary confirmation from preview A cannot be paired with preview B."""
    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "hv_mismatch@example.com")
        p1 = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=7)
        p2 = client.post("/orders/preview", headers=headers).json()

        hv_for_p1 = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": p1["confirmation_id"]},
            headers=headers,
        ).json()["high_value_confirmation_id"]

        mismatch = client.post(
            "/orders",
            json={
                "confirmation_id": p2["confirmation_id"],
                "high_value_confirmation_id": hv_for_p1,
            },
            headers=headers,
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["code"] == "HIGH_VALUE_CONFIRMATION_MISMATCH"


def test_order_confirmation_rejects_item_swap_qty_change_and_offsetting_price_drift(
    seeded_app, db_session: Session
) -> None:
    """Preview snapshot hash blocks item swaps, qty swaps, offsetting unit-price drift, and null hashes."""
    from app.models import CartItem

    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "snapshot@example.com")

        # Set D0001 and D0005 to equal price ₹200 so swaps keep total_amount identical.
        d1 = db_session.get(Dish, "D0001")
        d5 = db_session.get(Dish, "D0005")
        assert d1 is not None and d5 is not None
        d1.price = 200
        d5.price = 200
        db_session.commit()

        # 1. Item swap with IDENTICAL total (1×D0001 ₹200 -> 1×D0005 ₹200).
        p_swap = _add_to_cart_and_preview(client, headers, dish_id="D0001", quantity=1)
        assert p_swap["total_amount"] == 200
        item_row = db_session.scalar(select(CartItem).where(CartItem.cart_id == p_swap["cart_id"]))
        assert item_row is not None
        assert client.delete(f"/cart/items/{item_row.id}", headers=headers).status_code == 200
        assert client.post("/cart/items", json={"dish_id": "D0005", "quantity": 1}, headers=headers).status_code == 201
        swap_res = client.post("/orders", json={"confirmation_id": p_swap["confirmation_id"]}, headers=headers)
        assert swap_res.status_code == 409
        assert swap_res.json()["code"] == "CART_SNAPSHOT_MISMATCH"

        # 2. Quantity change with IDENTICAL total (2×D0001 + 1×D0005 -> 1×D0001 + 2×D0005 = ₹600).
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 2}, headers=headers).status_code == 201
        p_qty = client.post("/orders/preview", headers=headers).json()
        assert p_qty["total_amount"] == 600
        rows = {
            r.dish_id: r
            for r in db_session.scalars(select(CartItem).where(CartItem.cart_id == p_qty["cart_id"])).all()
        }
        assert client.patch(f"/cart/items/{rows['D0001'].id}", json={"quantity": 1}, headers=headers).status_code == 200
        assert client.patch(f"/cart/items/{rows['D0005'].id}", json={"quantity": 2}, headers=headers).status_code == 200
        qty_res = client.post("/orders", json={"confirmation_id": p_qty["confirmation_id"]}, headers=headers)
        assert qty_res.status_code == 409
        assert qty_res.json()["code"] == "CART_SNAPSHOT_MISMATCH"

        # 3. Offsetting unit-price drift with IDENTICAL total (1×₹200 + 2×₹200 -> 1×₹300 + 2×₹150 = ₹600).
        p_drift = client.post("/orders/preview", headers=headers).json()
        assert p_drift["total_amount"] == 600
        d1 = db_session.get(Dish, "D0001")
        d5 = db_session.get(Dish, "D0005")
        assert d1 is not None and d5 is not None
        d1.price = 300
        d5.price = 150
        db_session.commit()
        drift_res = client.post("/orders", json={"confirmation_id": p_drift["confirmation_id"]}, headers=headers)
        assert drift_res.status_code == 409
        assert drift_res.json()["code"] == "CART_SNAPSHOT_MISMATCH"

        # 4. Null/missing cart_snapshot_hash fails closed (cannot bypass snapshot verification).
        p_null = client.post("/orders/preview", headers=headers).json()
        conf_null = db_session.get(OrderConfirmation, p_null["confirmation_id"])
        assert conf_null is not None and conf_null.cart_snapshot_hash is not None
        conf_null.cart_snapshot_hash = None
        db_session.commit()
        null_res = client.post("/orders", json={"confirmation_id": p_null["confirmation_id"]}, headers=headers)
        assert null_res.status_code == 409
        assert null_res.json()["code"] == "CART_SNAPSHOT_MISMATCH"

        # 5. Unchanged cart with valid snapshot succeeds.
        p_ok = client.post("/orders/preview", headers=headers).json()
        ok_res = client.post("/orders", json={"confirmation_id": p_ok["confirmation_id"]}, headers=headers)
        assert ok_res.status_code == 201
        assert ok_res.json()["total_amount"] == 600


def test_high_value_confirmation_rejects_offsetting_price_drift_same_total(
    seeded_app, db_session: Session
) -> None:
    """High-value secondary confirmation also rejects offsetting unit-price changes even if total stays ₹2,400."""
    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "hv_snapshot@example.com")
        d1 = db_session.get(Dish, "D0001")
        d5 = db_session.get(Dish, "D0005")
        assert d1 is not None and d5 is not None
        d1.price = 300
        d5.price = 300
        db_session.commit()

        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 4}, headers=headers).status_code == 201
        assert client.post("/cart/items", json={"dish_id": "D0005", "quantity": 4}, headers=headers).status_code == 201
        preview = client.post("/orders/preview", headers=headers).json()
        assert preview["total_amount"] == 2400
        assert preview["requires_high_value_confirmation"] is True

        hv = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": preview["confirmation_id"]},
            headers=headers,
        ).json()

        # Offset prices: 4×₹350 + 4×₹250 = ₹2,400 (identical total, different unit prices!).
        d1 = db_session.get(Dish, "D0001")
        d5 = db_session.get(Dish, "D0005")
        assert d1 is not None and d5 is not None
        d1.price = 350
        d5.price = 250
        db_session.commit()

        blocked_hv = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": preview["confirmation_id"]},
            headers=headers,
        )
        assert blocked_hv.status_code == 409
        assert blocked_hv.json()["code"] == "CART_SNAPSHOT_MISMATCH"

        blocked_place = client.post(
            "/orders",
            json={
                "confirmation_id": preview["confirmation_id"],
                "high_value_confirmation_id": hv["high_value_confirmation_id"],
            },
            headers=headers,
        )
        assert blocked_place.status_code == 409
        assert blocked_place.json()["code"] == "CART_SNAPSHOT_MISMATCH"
        assert db_session.scalar(select(func.count(Order.id))) == 0
