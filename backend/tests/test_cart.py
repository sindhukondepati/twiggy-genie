"""Tests for cart CRUD, server-side pricing, isolation, and business rules."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import SEED_DATA_DIR
from app.models import Dish, Restaurant
from scripts.seed_database import seed_database


@pytest.fixture()
def seeded_app(test_app, db_session: Session):
    seed_database(db_session, seed_dir=SEED_DATA_DIR)
    return test_app


def _create_user_headers(
    client: TestClient,
    email: str,
    *,
    diet: str | None = None,
    allergens: list[str] | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> dict[str, str]:
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": email.split("@")[0]},
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
    patch_payload: dict[str, object] = {}
    if diet is not None:
        patch_payload["diet"] = diet
    if allergens is not None:
        patch_payload["allergens"] = allergens
    if lat is not None and lng is not None:
        patch_payload["delivery_lat"] = lat
        patch_payload["delivery_lng"] = lng
    if patch_payload:
        assert client.patch("/profile", json=patch_payload, headers=headers).status_code == 200
    return headers


def test_cart_requires_authentication(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        assert client.get("/cart").status_code == 401
        assert client.get("/carts/some-cart-id").status_code == 401
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 1}).status_code == 401
        assert client.patch("/cart/items/item-id", json={"quantity": 2}).status_code == 401
        assert client.delete("/cart/items/item-id").status_code == 401
        assert client.post("/cart/validate").status_code == 401


def test_cart_crud_and_server_side_pricing(seeded_app, db_session: Session) -> None:
    with TestClient(seeded_app) as client:
        headers = _create_user_headers(
            client,
            "shopper@example.com",
            lat=13.0000,
            lng=77.6000,
        )

        # Empty initial active cart
        empty = client.get("/cart", headers=headers)
        assert empty.status_code == 200
        assert empty.json()["items"] == []
        assert empty.json()["total_amount"] == 0
        assert empty.json()["restaurant_id"] is None

        # Validate empty cart rejected
        assert client.post("/cart/validate", headers=headers).status_code == 422

        # Client-submitted price/total fields must be rejected
        tampered = client.post(
            "/cart/items",
            json={"dish_id": "D0001", "quantity": 1, "unit_price": 1},
            headers=headers,
        )
        assert tampered.status_code == 422

        # Add D0001 (price 343) qty 2 -> 686
        add1 = client.post(
            "/cart/items",
            json={"dish_id": "D0001", "quantity": 2},
            headers=headers,
        )
        assert add1.status_code == 201
        c1 = add1.json()
        assert c1["restaurant_id"] == "R001"
        assert c1["item_count"] == 2
        assert c1["total_amount"] == 343 * 2
        assert c1["eta"] is not None and c1["eta"]["coordinates_available"] is True

        # Adding same dish increments quantity to 3
        add_dup = client.post(
            "/cart/items",
            json={"dish_id": "D0001", "quantity": 1},
            headers=headers,
        )
        assert add_dup.status_code == 201
        assert add_dup.json()["item_count"] == 3
        assert add_dup.json()["total_amount"] == 343 * 3
        item_id = add_dup.json()["items"][0]["id"]

        # Update quantity to 4
        upd = client.patch(
            f"/cart/items/{item_id}",
            json={"quantity": 4},
            headers=headers,
        )
        assert upd.status_code == 200
        assert upd.json()["total_amount"] == 343 * 4

        # Simulate server-side DB price update; cart recalculates authoritatively
        dish = db_session.get(Dish, "D0001")
        assert dish is not None
        dish.price = 400
        db_session.commit()

        prepared = client.post("/cart/validate", headers=headers)
        assert prepared.status_code == 200
        assert prepared.json()["ready_for_order"] is True
        assert prepared.json()["cart"]["total_amount"] == 400 * 4
        assert prepared.json()["cart"]["items"][0]["unit_price"] == 400

        # Removing last item resets restaurant_id to None
        removed = client.delete(f"/cart/items/{item_id}", headers=headers)
        assert removed.status_code == 200
        assert removed.json()["items"] == []
        assert removed.json()["total_amount"] == 0
        assert removed.json()["restaurant_id"] is None


def test_single_restaurant_per_cart_enforced(seeded_app, db_session: Session) -> None:
    r002_dish = db_session.scalar(select(Dish).where(Dish.restaurant_id == "R002"))
    assert r002_dish is not None

    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "onerest@example.com")

        first = client.post("/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
        assert first.status_code == 201
        first_item_id = first.json()["items"][0]["id"]

        # Adding dish from R002 conflicts
        conflict = client.post(
            "/cart/items",
            json={"dish_id": r002_dish.id, "quantity": 1},
            headers=headers,
        )
        assert conflict.status_code == 409

        # After clearing cart, switching to R002 succeeds
        assert client.delete(f"/cart/items/{first_item_id}", headers=headers).status_code == 200
        switched = client.post(
            "/cart/items",
            json={"dish_id": r002_dish.id, "quantity": 1},
            headers=headers,
        )
        assert switched.status_code == 201
        assert switched.json()["restaurant_id"] == "R002"


def test_closed_restaurant_rejected(seeded_app, db_session: Session) -> None:
    closed_dish = db_session.scalar(select(Dish).where(Dish.restaurant_id == "R013"))
    assert closed_dish is not None

    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "closed@example.com")

        # Cannot add dish from closed restaurant R013
        res = client.post(
            "/cart/items",
            json={"dish_id": closed_dish.id, "quantity": 1},
            headers=headers,
        )
        assert res.status_code == 409

        # Add from open R001, then close R001 -> PATCH and validate must reject with 409
        added = client.post("/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
        assert added.status_code == 201
        item_id = added.json()["items"][0]["id"]

        r001 = db_session.get(Restaurant, "R001")
        assert r001 is not None
        r001.is_open = False
        db_session.commit()

        assert client.patch(f"/cart/items/{item_id}", json={"quantity": 2}, headers=headers).status_code == 409
        assert client.post("/cart/validate", headers=headers).status_code == 409


def test_dietary_and_allergen_restrictions(seeded_app, db_session: Session) -> None:
    egg_dish = db_session.scalar(select(Dish).where(Dish.veg_type == "egg", Dish.restaurant_id != "R013"))
    assert egg_dish is not None
    open_ids = set(db_session.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(True))).all())
    nonveg_dish = db_session.scalar(
        select(Dish).where(Dish.veg_type == "nonveg", Dish.restaurant_id.in_(open_ids))
    )
    assert nonveg_dish is not None

    with TestClient(seeded_app) as client:
        # Veg user cannot add nonveg (D0002) or egg dish
        veg_headers = _create_user_headers(client, "veg@example.com", diet="veg")
        assert client.post("/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=veg_headers).status_code == 422
        assert (
            client.post("/cart/items", json={"dish_id": egg_dish.id, "quantity": 1}, headers=veg_headers).status_code
            == 422
        )
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=veg_headers).status_code == 201

        # Jain user cannot add non-Jain veg dish (D0001 has jain_friendly=False)
        jain_headers = _create_user_headers(client, "jain@example.com", diet="jain")
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=jain_headers).status_code == 422
        # D0005 (Idli Sambar) is veg and jain_friendly=True
        assert client.post("/cart/items", json={"dish_id": "D0005", "quantity": 1}, headers=jain_headers).status_code == 201

        # Eggetarian can add veg/egg (if restaurant open), cannot add nonveg
        egg_headers = _create_user_headers(client, "egg@example.com", diet="eggetarian")
        assert (
            client.post("/cart/items", json={"dish_id": nonveg_dish.id, "quantity": 1}, headers=egg_headers).status_code
            == 422
        )
        if egg_dish.restaurant_id in open_ids:
            assert (
                client.post("/cart/items", json={"dish_id": egg_dish.id, "quantity": 1}, headers=egg_headers).status_code
                == 201
            )

        # Allergen violation: D0010 contains peanut; D0003 contains gluten & tree_nut
        peanut_headers = _create_user_headers(client, "allergy@example.com", allergens=["peanut"])
        assert (
            client.post("/cart/items", json={"dish_id": "D0010", "quantity": 1}, headers=peanut_headers).status_code
            == 422
        )
        # Adding D0003 succeeds, then updating profile to add "gluten" makes /cart/validate fail
        assert (
            client.post("/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=peanut_headers).status_code
            == 201
        )
        assert (
            client.patch("/profile", json={"allergens": ["peanut", "gluten"]}, headers=peanut_headers).status_code
            == 200
        )
        assert client.post("/cart/validate", headers=peanut_headers).status_code == 422


def test_invalid_dish_ids_quantities_and_cross_user_isolation(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        headers_a = _create_user_headers(client, "carta@example.com")
        headers_b = _create_user_headers(client, "cartb@example.com")

        # Invalid dish ID and quantities
        assert client.post("/cart/items", json={"dish_id": "D9999", "quantity": 1}, headers=headers_a).status_code == 404
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 0}, headers=headers_a).status_code == 422
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": -2}, headers=headers_a).status_code == 422
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 101}, headers=headers_a).status_code == 422

        # Add item to User A's cart
        cart_a = client.post("/cart/items", json={"dish_id": "D0001", "quantity": 60}, headers=headers_a).json()
        cart_a_id = cart_a["id"]
        item_a_id = cart_a["items"][0]["id"]

        # Exceeding cumulative max quantity 100 rejected
        assert client.post("/cart/items", json={"dish_id": "D0001", "quantity": 50}, headers=headers_a).status_code == 422

        # User B CANNOT view, patch, or delete User A's cart/item
        assert client.get(f"/carts/{cart_a_id}", headers=headers_b).status_code == 403
        assert client.patch(f"/cart/items/{item_a_id}", json={"quantity": 1}, headers=headers_b).status_code == 403
        assert client.delete(f"/cart/items/{item_a_id}", headers=headers_b).status_code == 403

        # User B's own cart remains empty and unaffected; User A's cart intact
        assert client.get("/cart", headers=headers_b).json()["items"] == []
        assert client.get(f"/carts/{cart_a_id}", headers=headers_a).json()["item_count"] == 60


def test_add_item_integrity_error_returns_409_not_500(
    seeded_app, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Duplicate-item IntegrityError during commit must return HTTP 409, never 500."""
    from sqlalchemy.exc import IntegrityError

    with TestClient(seeded_app) as client:
        headers = _create_user_headers(client, "integrity@example.com")
        real_commit = db_session.commit
        call_count = 0

        def _fail_item_commit() -> None:
            nonlocal call_count
            call_count += 1
            # Let initial empty cart creation commit succeed; fail cart-item commit.
            if call_count >= 2:
                raise IntegrityError("INSERT INTO cart_items", {}, Exception("duplicate key"))
            real_commit()

        # First ensure cart exists via GET /cart, then inject failure on POST /cart/items.
        assert client.get("/cart", headers=headers).status_code == 200
        call_count = 1
        monkeypatch.setattr(db_session, "commit", _fail_item_commit)

        res = client.post(
            "/cart/items",
            json={"dish_id": "D0001", "quantity": 1},
            headers=headers,
        )
        assert res.status_code == 409
        assert "concurrently" in res.json()["detail"].lower()

        monkeypatch.setattr(db_session, "commit", real_commit)
        assert client.get("/cart", headers=headers).json()["items"] == []


def test_concurrent_add_same_dish_to_active_cart(test_engine, db_session: Session) -> None:
    """Two concurrent sessions adding D0001 to the same active cart serialize cleanly without 500."""
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy.orm import sessionmaker

    from app.models import User
    from app.services.cart_service import CartConflictError, add_item_to_cart

    if test_engine.dialect.name != "postgresql":
        pytest.skip("True row-level FOR UPDATE concurrency verification requires PostgreSQL.")

    seed_database(db_session, seed_dir=SEED_DATA_DIR)
    session_factory = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    from app.schemas.auth import SignupRequest
    from app.services.auth_service import signup_user
    from app.services.cart_service import get_or_create_active_cart

    with session_factory() as setup_db:
        auth = signup_user(
            setup_db,
            SignupRequest(
                email="concurrent@example.com",
                password="StrongPassword123!",
                full_name="Concurrent User",
            ),
        )
        user_id = auth.user.id
        setup_user = setup_db.get(User, user_id)
        assert setup_user is not None
        # Ensure active cart exists before firing concurrent adds.
        get_or_create_active_cart(setup_db, setup_user)

    def _worker(qty: int) -> tuple[str, int | None]:
        with session_factory() as worker_db:
            worker_user = worker_db.get(User, user_id)
            assert worker_user is not None
            try:
                cart = add_item_to_cart(worker_db, worker_user, dish_id="D0001", quantity=qty)
                return ("ok", cart.item_count)
            except CartConflictError:
                return ("conflict", None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_worker, [2, 3]))

    statuses = [status for status, _ in outcomes]
    assert all(s in ("ok", "conflict") for s in statuses)
    assert "ok" in statuses

    with session_factory() as verify_db:
        verify_user = verify_db.get(User, user_id)
        assert verify_user is not None
        from app.services.cart_service import build_cart_response
        from app.services.profile_service import get_or_create_profile

        final_cart = build_cart_response(
            verify_db,
            get_or_create_active_cart(verify_db, verify_user),
            get_or_create_profile(verify_db, verify_user),
        )
        expected_qty = (2 if outcomes[0][0] == "ok" else 0) + (3 if outcomes[1][0] == "ok" else 0)
        assert final_cart.item_count == expected_qty
        assert final_cart.total_amount == expected_qty * 343
        assert len(final_cart.items) == 1


def test_concurrent_first_time_active_cart_creation_postgresql(
    test_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two concurrent PostgreSQL sessions creating a user's first active cart converge on one row."""
    from concurrent.futures import ThreadPoolExecutor
    import threading

    from sqlalchemy import event, func
    from sqlalchemy.orm import sessionmaker

    from app.models import Cart, User
    from app.schemas.auth import SignupRequest
    from app.services import cart_service
    from app.services.auth_service import signup_user

    if test_engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL partial unique index concurrency verification requires PostgreSQL.")

    session_factory = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    with session_factory() as setup_db:
        auth = signup_user(
            setup_db,
            SignupRequest(
                email="first-cart-race@example.com",
                password="StrongPassword123!",
                full_name="First Cart Race",
            ),
        )
        user_id = auth.user.id
        # Verify genuinely zero carts exist before the race.
        initial_count = setup_db.scalar(
            select(func.count()).select_from(Cart).where(Cart.user_id == user_id)
        )
        assert initial_count == 0

    # Force both threads to observe "no active cart" before either inserts,
    # guaranteeing a genuine PostgreSQL race against uq_carts_user_active.
    real_query_active_cart = cart_service._query_active_cart
    barrier = threading.Barrier(2, timeout=10)
    thread_state = threading.local()

    def _synchronized_query(db: Session, target_user_id: str, *, for_update: bool = False):
        result = real_query_active_cart(db, target_user_id, for_update=for_update)
        if result is None and not getattr(thread_state, "waited", False):
            thread_state.waited = True
            barrier.wait()
        return result

    monkeypatch.setattr(cart_service, "_query_active_cart", _synchronized_query)

    unique_violations: list[str | None] = []

    def _record_unique_violation(exception_context) -> None:
        orig = exception_context.original_exception
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if sqlstate == "23505":
            diag = getattr(orig, "diag", None)
            unique_violations.append(getattr(diag, "constraint_name", None))

    event.listen(test_engine, "handle_error", _record_unique_violation)
    try:
        def _worker(_: int) -> tuple[str, str, str]:
            with session_factory() as worker_db:
                worker_user = worker_db.get(User, user_id)
                assert worker_user is not None
                cart = cart_service.get_or_create_active_cart(
                    worker_db, worker_user, for_update=True
                )
                return (cart.id, cart.user_id, cart.status)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(_worker, [0, 1]))
    finally:
        event.remove(test_engine, "handle_error", _record_unique_violation)

    assert len(results) == 2
    assert results[0][0] == results[1][0]
    assert all(r[1] == user_id and r[2] == "active" for r in results)
    assert unique_violations == ["uq_carts_user_active"]

    with session_factory() as verify_db:
        active_carts = verify_db.scalars(
            select(Cart).where(Cart.user_id == user_id, Cart.status == "active")
        ).all()
        assert len(active_carts) == 1
        assert active_carts[0].id == results[0][0]


def test_active_cart_sequential_reuse_and_per_user_isolation(db_session: Session) -> None:
    """Sequential calls reuse the active cart; different users get independent active carts."""
    from sqlalchemy import func

    from app.models import Cart, User
    from app.schemas.auth import SignupRequest
    from app.services.auth_service import signup_user
    from app.services.cart_service import get_or_create_active_cart

    user_a = db_session.get(
        User,
        signup_user(
            db_session,
            SignupRequest(
                email="reuse-a@example.com",
                password="StrongPassword123!",
                full_name="Reuse A",
            ),
        ).user.id,
    )
    user_b = db_session.get(
        User,
        signup_user(
            db_session,
            SignupRequest(
                email="reuse-b@example.com",
                password="StrongPassword123!",
                full_name="Reuse B",
            ),
        ).user.id,
    )
    assert user_a is not None and user_b is not None

    cart_a1 = get_or_create_active_cart(db_session, user_a)
    cart_a2 = get_or_create_active_cart(db_session, user_a)
    assert cart_a1.id == cart_a2.id

    cart_b = get_or_create_active_cart(db_session, user_b)
    assert cart_b.id != cart_a1.id
    assert cart_b.status == "active"

    # Non-active historical cart does not block creating a new active cart.
    cart_a1.status = "checked_out"
    db_session.commit()
    cart_a3 = get_or_create_active_cart(db_session, user_a)
    assert cart_a3.id != cart_a1.id
    assert cart_a3.status == "active"

    active_count_a = db_session.scalar(
        select(func.count())
        .select_from(Cart)
        .where(Cart.user_id == user_a.id, Cart.status == "active")
    )
    assert active_count_a == 1


def test_get_or_create_active_cart_propagates_unrelated_integrity_error(
    db_session: Session,
) -> None:
    """Unrelated IntegrityError (e.g. FK violation) must not be swallowed."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.models import User
    from app.services.cart_service import get_or_create_active_cart

    missing_user = User(
        id="00000000-0000-0000-0000-000000000000",
        email="ghost@example.com",
        hashed_password="unused",
        full_name="Ghost User",
    )

    with pytest.raises(IntegrityError):
        get_or_create_active_cart(db_session, missing_user)

    # Session must have been rolled back and remain usable after the failure.
    assert db_session.execute(text("SELECT 1")).scalar() == 1


def test_get_or_create_active_cart_reraises_if_winner_missing_after_conflict(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If uq_carts_user_active fires but no active cart exists after rollback, propagate the error."""
    from sqlalchemy.exc import IntegrityError

    from app.models import User
    from app.schemas.auth import SignupRequest
    from app.services.auth_service import signup_user
    from app.services.cart_service import get_or_create_active_cart

    user = db_session.get(
        User,
        signup_user(
            db_session,
            SignupRequest(
                email="missing-winner@example.com",
                password="StrongPassword123!",
                full_name="Missing Winner",
            ),
        ).user.id,
    )
    assert user is not None

    class _FakeDiag:
        constraint_name = "uq_carts_user_active"

    class _FakePgUniqueError(Exception):
        sqlstate = "23505"
        diag = _FakeDiag()

    def _fail_commit() -> None:
        raise IntegrityError("INSERT INTO carts", {}, _FakePgUniqueError("duplicate key"))

    monkeypatch.setattr(db_session, "commit", _fail_commit)

    with pytest.raises(IntegrityError) as exc_info:
        get_or_create_active_cart(db_session, user)
    assert "uq_carts_user_active" in str(getattr(exc_info.value.orig, "diag").constraint_name)
