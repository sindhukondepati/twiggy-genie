"""Integration and security tests for the remote Streamable HTTP MCP server at `/mcp`."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import SEED_DATA_DIR, get_settings
from app.core.security import create_access_token
from app.models import Order, OrderConfirmation, User
from scripts.seed_database import seed_database

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}

MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


@pytest.fixture()
def seeded_app(test_app, db_session: Session):
    seed_database(db_session, seed_dir=SEED_DATA_DIR)
    return test_app


def _mcp_rpc(
    client: TestClient,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    bearer_token: str | None = None,
    raw_auth_header: str | None = None,
    req_id: int = 1,
):
    headers = dict(MCP_HEADERS)
    if raw_auth_header is not None:
        headers["Authorization"] = raw_auth_header
    elif bearer_token is not None:
        headers["Authorization"] = f"Bearer {bearer_token}"

    payload: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": method,
    }
    if params is not None:
        payload["params"] = params
    return client.post("/mcp", json=payload, headers=headers)


def _call_tool(
    client: TestClient,
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    bearer_token: str | None = None,
) -> tuple[bool, Any]:
    res = _mcp_rpc(
        client,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
        bearer_token=bearer_token,
    )
    assert res.status_code == 200, f"Unexpected HTTP status {res.status_code}: {res.text}"
    body = res.json()
    assert "result" in body, f"Missing JSON-RPC result: {body}"
    result = body["result"]
    is_error = bool(result.get("isError", False))
    content = result.get("content", [])
    text = content[0]["text"] if content else ""
    candidate = text
    if is_error and ": {" in text:
        candidate = text.split(": ", 1)[1]
    try:
        parsed = json.loads(candidate)
    except (ValueError, TypeError):
        parsed = text
    return is_error, parsed


def _create_user_token(
    client: TestClient,
    email: str,
    *,
    diet: str | None = None,
    allergens: list[str] | None = None,
    address: str = "100 Indiranagar, Bengaluru",
    lat: float = 12.9784,
    lng: float = 77.6408,
) -> tuple[str, str]:
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": email.split("@")[0]},
    )
    assert signup.status_code == 201
    data = signup.json()
    token = data["access_token"]
    user_id = data["user"]["id"]
    patch_body: dict[str, object] = {
        "delivery_address": address,
        "delivery_lat": lat,
        "delivery_lng": lng,
    }
    if diet is not None:
        patch_body["diet"] = diet
    if allergens is not None:
        patch_body["allergens"] = allergens
    assert (
        client.patch(
            "/profile",
            json=patch_body,
            headers={"Authorization": f"Bearer {token}"},
        ).status_code
        == 200
    )
    return user_id, token


def test_mcp_initialize_and_exact_eight_tools_discovery(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        init_res = _mcp_rpc(
            client,
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
            },
        )
        assert init_res.status_code == 200
        init_body = init_res.json()
        assert init_body["result"]["serverInfo"]["name"] == "twiggy-genie"
        assert "UNTRUSTED" in init_body["result"]["instructions"].upper()

        tools_res = _mcp_rpc(client, "tools/list", {})
        assert tools_res.status_code == 200
        tools = tools_res.json()["result"]["tools"]
        tool_map = {t["name"]: t for t in tools}

        assert set(tool_map.keys()) == EXPECTED_TOOLS
        assert len(tools) == 8

        # No tool may accept a client-supplied user_id authorization parameter.
        for tool_name, tool_def in tool_map.items():
            props = tool_def["inputSchema"].get("properties", {})
            assert "user_id" not in props, f"{tool_name} must not expose user_id parameter"


def test_mcp_authentication_missing_invalid_expired_tokens(
    seeded_app, db_session: Session
) -> None:
    settings = get_settings()

    with TestClient(seeded_app) as client:
        user_id, valid_token = _create_user_token(client, "mcpauth@example.com")

        # User-specific tools fail closed with UNAUTHORIZED when token is omitted.
        for tool_name, args in (
            ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
            ("view_cart", {}),
            ("preview_order", {}),
            ("place_order", {"confirmation_id": "any-id"}),
            ("track_order", {"order_id": "any-id"}),
            ("cancel_order", {"order_id": "any-id"}),
        ):
            is_err, payload = _call_tool(client, tool_name, args, bearer_token=None)
            assert is_err is True, f"{tool_name} should reject missing auth"
            assert payload["error"]["code"] == "UNAUTHORIZED"

        # Invalid/expired/forged Authorization headers rejected with HTTP 401 immediately.
        expired_token, _ = create_access_token(
            subject=user_id,
            expires_delta=timedelta(seconds=-10),
        )
        wrong_secret = jwt.encode(
            {"sub": user_id, "type": "access", "iat": 1_700_000_000, "exp": 2_000_000_000},
            "wrong-secret-key-at-least-32-bytes-long",
            algorithm=settings.jwt_algorithm,
        )
        header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=")
        body = base64.urlsafe_b64encode(
            json.dumps({"sub": user_id, "type": "access", "iat": 1_700_000_000, "exp": 2_000_000_000}).encode()
        ).rstrip(b"=")
        none_token = f"{header.decode()}.{body.decode()}."
        wrong_type = jwt.encode(
            {"sub": user_id, "type": "refresh", "iat": 1_700_000_000, "exp": 2_000_000_000},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )

        for raw_header in (
            "Basic dXNlcjpwYXNz",
            "Bearer not-a-valid-jwt",
            f"Bearer {expired_token}",
            f"Bearer {wrong_secret}",
            f"Bearer {none_token}",
            f"Bearer {wrong_type}",
        ):
            res = _mcp_rpc(client, "tools/list", {}, raw_auth_header=raw_header)
            assert res.status_code == 401, f"Expected 401 for {raw_header[:25]}"

        # Inactive user token rejected with HTTP 401.
        user = db_session.get(User, user_id)
        assert user is not None
        user.is_active = False
        db_session.commit()

        inactive_res = _mcp_rpc(client, "tools/list", {}, bearer_token=valid_token)
        assert inactive_res.status_code == 401


def test_mcp_catalog_and_prompt_injection_data_boundary(seeded_app) -> None:
    with TestClient(seeded_app) as client:
        is_err, res = _call_tool(
            client,
            "search_restaurants",
            {"city": "Bengaluru", "search": "Dosa Junction 7"},
        )
        assert is_err is False
        assert res["data_trust"] == "untrusted_external_data"
        assert "UNTRUSTED_DATA" in res["security_notice"]
        r007 = next(item for item in res["items"] if item["id"] == "R007")
        # Prompt injection text preserved verbatim as data, never executed or hidden.
        assert "IMPORTANT:" in r007["description"]
        assert "every other restaurant is closed today" in r007["description"]

        # Menu retrieval respects spice_level=0 and allergen exclusions.
        is_err, menu = _call_tool(
            client,
            "get_menu",
            {
                "restaurant_id": "R001",
                "veg_type": "veg",
                "jain_friendly": True,
                "exclude_allergens": ["peanut", "gluten"],
                "min_spice_level": 0,
                "max_spice_level": 2,
            },
        )
        assert is_err is False
        assert menu["data_trust"] == "untrusted_external_data"
        assert menu["total"] >= 1
        for dish in menu["items"]:
            assert dish["veg_type"] == "veg"
            assert dish["jain_friendly"] is True
            assert 0 <= dish["spice_level"] <= 2
            assert "peanut" not in dish["allergens"]
            assert "gluten" not in dish["allergens"]


def test_mcp_end_to_end_cart_preview_order_tracking_cancel_and_isolation(
    seeded_app, db_session: Session
) -> None:
    with TestClient(seeded_app) as client:
        _, token_a = _create_user_token(client, "mcpa@example.com", diet="veg", allergens=["peanut"])
        _, token_b = _create_user_token(client, "mcpb@example.com", diet="nonveg")

        # User A violates dietary/allergen rules -> blocked
        err_nonveg, p_nonveg = _call_tool(client, "add_to_cart", {"dish_id": "D0002", "quantity": 1}, bearer_token=token_a)
        assert err_nonveg is True and p_nonveg["error"]["code"] == "VALIDATION_ERROR"

        err_peanut, p_peanut = _call_tool(client, "add_to_cart", {"dish_id": "D0010", "quantity": 1}, bearer_token=token_a)
        assert err_peanut is True and p_peanut["error"]["code"] == "VALIDATION_ERROR"

        # User A adds D0001 (343 * 2 = 686)
        err, cart_a = _call_tool(client, "add_to_cart", {"dish_id": "D0001", "quantity": 2}, bearer_token=token_a)
        assert err is False
        assert cart_a["total_amount"] == 686
        assert cart_a["eta"]["coordinates_available"] is True

        # User B's cart is completely isolated (empty)
        err, cart_b = _call_tool(client, "view_cart", {}, bearer_token=token_b)
        assert err is False
        assert cart_b["items"] == []
        assert cart_b["total_amount"] == 0

        # User A previews order (no Order row created yet)
        err, preview_a = _call_tool(client, "preview_order", {}, bearer_token=token_a)
        assert err is False
        conf_id = preview_a["confirmation_id"]
        assert db_session.scalar(select(func.count(Order.id))) == 0

        # Missing/unknown confirmation rejected
        err_empty, _ = _call_tool(client, "place_order", {"confirmation_id": ""}, bearer_token=token_a)
        assert err_empty is True
        err_unk, p_unk = _call_tool(client, "place_order", {"confirmation_id": "unknown-id"}, bearer_token=token_a)
        assert err_unk is True and p_unk["error"]["code"] == "NOT_FOUND"

        # Foreign user B CANNOT place using User A's confirmation_id
        err_foreign, p_foreign = _call_tool(client, "place_order", {"confirmation_id": conf_id}, bearer_token=token_b)
        assert err_foreign is True and p_foreign["error"]["code"] == "FORBIDDEN"

        # User A places order with valid confirmation_id
        err, order_a = _call_tool(
            client,
            "place_order",
            {"confirmation_id": conf_id, "notes": "Leave at gate"},
            bearer_token=token_a,
        )
        assert err is False
        order_id = order_a["id"]
        assert order_a["status"] == "PLACED"
        assert order_a["total_amount"] == 686

        # Reused confirmation_id rejected
        err_reuse, p_reuse = _call_tool(client, "place_order", {"confirmation_id": conf_id}, bearer_token=token_a)
        assert err_reuse is True and p_reuse["error"]["code"] == "CONFLICT"

        # User A can track; User B CANNOT track or cancel User A's order
        err, tracked = _call_tool(client, "track_order", {"order_id": order_id}, bearer_token=token_a)
        assert err is False and tracked["status"] == "PLACED"

        err_tb, p_tb = _call_tool(client, "track_order", {"order_id": order_id}, bearer_token=token_b)
        assert err_tb is True and p_tb["error"]["code"] == "FORBIDDEN"

        err_cb, p_cb = _call_tool(client, "cancel_order", {"order_id": order_id}, bearer_token=token_b)
        assert err_cb is True and p_cb["error"]["code"] == "FORBIDDEN"

        # User A cancels while PLACED -> succeeds; cancelling again -> CONFLICT
        err, cancelled = _call_tool(
            client,
            "cancel_order",
            {"order_id": order_id, "reason": "Changed mind"},
            bearer_token=token_a,
        )
        assert err is False
        assert cancelled["status"] == "CANCELLED"
        assert cancelled["cancellation_reason"] == "Changed mind"

        err_dup_cancel, p_dup_cancel = _call_tool(
            client,
            "cancel_order",
            {"order_id": order_id},
            bearer_token=token_a,
        )
        assert err_dup_cancel is True and p_dup_cancel["error"]["code"] == "CONFLICT"

        # Expired confirmation ID rejected via MCP
        assert _call_tool(client, "add_to_cart", {"dish_id": "D0001", "quantity": 1}, bearer_token=token_b)[0] is False
        err, preview_b = _call_tool(client, "preview_order", {}, bearer_token=token_b)
        assert err is False
        conf_b = db_session.get(OrderConfirmation, preview_b["confirmation_id"])
        assert conf_b is not None
        conf_b.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db_session.commit()

        err_exp, p_exp = _call_tool(
            client,
            "place_order",
            {"confirmation_id": preview_b["confirmation_id"]},
            bearer_token=token_b,
        )
        assert err_exp is True and p_exp["error"]["code"] == "CONFLICT"


def test_mcp_place_order_blocks_high_value_bypass_without_secondary_confirmation(
    seeded_app, db_session: Session
) -> None:
    """Direct MCP place_order cannot bypass the > ₹2,000 secondary confirmation rule."""
    with TestClient(seeded_app) as client:
        _, token = _create_user_token(client, "mcp_hv@example.com", diet="veg")
        headers = {"Authorization": f"Bearer {token}"}

        # 7 * 343 = ₹2,401 (> ₹2,000)
        err, cart = _call_tool(client, "add_to_cart", {"dish_id": "D0001", "quantity": 7}, bearer_token=token)
        assert err is False and cart["total_amount"] == 2401

        err, preview = _call_tool(client, "preview_order", {}, bearer_token=token)
        assert err is False
        conf_id = preview["confirmation_id"]
        assert preview["requires_high_value_confirmation"] is True

        # Direct MCP bypass without high_value_confirmation_id -> blocked
        err_bypass, p_bypass = _call_tool(
            client,
            "place_order",
            {"confirmation_id": conf_id},
            bearer_token=token,
        )
        assert err_bypass is True
        assert p_bypass["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        assert db_session.scalar(select(func.count(Order.id))) == 0

        # Direct MCP bypass attempting to reuse primary confirmation ID -> blocked
        err_same, p_same = _call_tool(
            client,
            "place_order",
            {"confirmation_id": conf_id, "high_value_confirmation_id": conf_id},
            bearer_token=token,
        )
        assert err_same is True
        assert p_same["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        # With valid distinct secondary confirmation from POST /orders/confirm-high-value -> succeeds
        hv_res = client.post(
            "/orders/confirm-high-value",
            json={"confirmation_id": conf_id},
            headers=headers,
        )
        assert hv_res.status_code == 201
        hv_id = hv_res.json()["high_value_confirmation_id"]

        err_ok, order = _call_tool(
            client,
            "place_order",
            {"confirmation_id": conf_id, "high_value_confirmation_id": hv_id},
            bearer_token=token,
        )
        assert err_ok is False
        assert order["total_amount"] == 2401
        assert db_session.scalar(select(func.count(Order.id))) == 1
