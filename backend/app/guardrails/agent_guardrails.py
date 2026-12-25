"""Code-enforced safety guardrails for the Twiggy Genie Gemini agent.

These checks run deterministically in Python code before and after MCP tool
execution and do NOT rely on LLM prompt compliance.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from app.agent.memory import ConversationSession
from app.core.allergens import normalize_allergen_name
from app.core.config import get_settings
from app.guardrails.untrusted_data import UNTRUSTED_DATA_NOTICE
from app.models import UserProfile

ALLOWED_MCP_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)

CATALOG_TOOLS: frozenset[str] = frozenset({"search_restaurants", "get_menu"})

# Benign food-preference modifiers (e.g., "no onions", "without spicy sauce")
# must NOT be mistaken for order cancellation or negation of approval.
_CULINARY_MODIFIER_RE = re.compile(
    r"\b(?:with\s+)?(?:no|without)\s+(?:extra\s+|too\s+much\s+)?"
    r"(?:onions?|garlic|ginger|spice|spicy(?:\s+sauce)?|chilli|chili|sauce|"
    r"oil|salt|sugar|butter|ghee|cheese|coriander|cilantro|peanuts?|nuts?|"
    r"dairy|egg|eggs|ice|pickle|salad|mayo|mayonnaise|ketchup|pepper|"
    r"toppings?|gravy|cutlery|napkins?)\b",
    re.IGNORECASE,
)

# Strict patterns distinguishing view/preview/calculate/cancel intents from explicit approval.
_NON_APPROVAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(don'?t|do\s+not|never|wait|hold\s+on|stop|cancel|not\s+yet|"
        r"changed\s+my\s+mind|maybe|later|skip|abort|decline)\b",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*no\b", re.IGNORECASE),
    re.compile(
        r"\bno\s*[,.\s]*(?:thanks|thank\s+you|don'?t|not|wait|stop|cancel|order|please\s+don'?t)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(show|view|preview|calculate|check|estimate|summary|total|"
        r"how\s+much|what'?s\s+in|replace|remove|update|modify|search|find|menu)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\?$"),
)

_EXPLICIT_APPROVAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\byes\b.*\b(confirm|place|order|proceed|go\s+ahead|approve)\b", re.IGNORECASE),
    re.compile(r"\b(confirm|approve)\b.*\b(order|purchase|total|it|above|2000|2,000)\b", re.IGNORECASE),
    re.compile(r"\bplace\s+(the\s+|my\s+)?order\b", re.IGNORECASE),
    re.compile(r"^\s*(yes|confirm|confirmed|approve|approved|go\s+ahead|proceed)\s*[.!]*\s*$", re.IGNORECASE),
    re.compile(r"\bi\s+(explicitly\s+)?confirm\b", re.IGNORECASE),
    re.compile(r"\bconfirm\s+again\b", re.IGNORECASE),
    re.compile(r"\bsecond\s+confirm(ation)?\b", re.IGNORECASE),
    re.compile(r"\bproceed\s+with\s+(the\s+)?order\b", re.IGNORECASE),
)

_JWT_PATTERN = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{6,}")
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{12,}", re.IGNORECASE)
_GOOGLE_API_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")
_GROQ_API_KEY_PATTERN = re.compile(r"gsk_[0-9A-Za-z]{20,}")


@dataclass
class GuardrailDecision:
    """Outcome of a pre-execution code guardrail check."""

    allowed: bool
    sanitized_args: dict[str, Any]
    code: str | None = None
    reason: str | None = None
    event_note: str | None = None


def is_explicit_order_approval(user_message: str) -> bool:
    """Determine strictly from the user's latest text whether they explicitly approved placement."""
    raw = unicodedata.normalize("NFKC", user_message or "")
    raw = raw.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"\s+", " ", raw).strip()
    if not text:
        return False

    # Strip benign culinary preference modifiers only for negation screening.
    negation_screen_text = _CULINARY_MODIFIER_RE.sub(" ", text)
    negation_screen_text = re.sub(r"\s+", " ", negation_screen_text).strip()

    for pattern in _NON_APPROVAL_PATTERNS:
        if pattern.search(negation_screen_text):
            return False
    return any(pattern.search(text) for pattern in _EXPLICIT_APPROVAL_PATTERNS)


def validate_tool_call_shape(tool_name: str, raw_args: Any) -> GuardrailDecision:
    """Allow-list MCP tool names and strip any client/LLM-supplied user_id."""
    if tool_name not in ALLOWED_MCP_TOOLS:
        return GuardrailDecision(
            allowed=False,
            sanitized_args={},
            code="DISALLOWED_TOOL",
            reason=f"Tool '{tool_name}' is not permitted.",
            event_note=f"Blocked disallowed tool call: {tool_name}",
        )

    if raw_args is None:
        args: dict[str, Any] = {}
    elif isinstance(raw_args, dict):
        args = dict(raw_args)
    else:
        return GuardrailDecision(
            allowed=False,
            sanitized_args={},
            code="MALFORMED_TOOL_ARGS",
            reason=f"Tool arguments for '{tool_name}' must be a JSON object.",
            event_note=f"Blocked malformed arguments for {tool_name}",
        )

    event_note = None
    if "user_id" in args:
        args.pop("user_id", None)
        event_note = f"Stripped untrusted user_id argument from {tool_name}"

    return GuardrailDecision(allowed=True, sanitized_args=args, event_note=event_note)


def enforce_profile_on_menu_args(
    args: dict[str, Any],
    profile: UserProfile,
) -> GuardrailDecision:
    """Inject the authenticated user's saved diet & allergen exclusions into get_menu args."""
    updated = dict(args)
    events: list[str] = []

    profile_allergens = list(
        dict.fromkeys(
            normalize_allergen_name(a) for a in (profile.allergens or []) if a.strip()
        )
    )
    requested = updated.get("exclude_allergens")
    if requested is None:
        merged_allergens = list(profile_allergens)
    elif isinstance(requested, list):
        merged_allergens = list(
            dict.fromkeys(
                [normalize_allergen_name(str(a)) for a in requested if str(a).strip()]
                + profile_allergens
            )
        )
    else:
        return GuardrailDecision(
            allowed=False,
            sanitized_args=updated,
            code="MALFORMED_TOOL_ARGS",
            reason="exclude_allergens must be a list of strings.",
        )

    if merged_allergens:
        updated["exclude_allergens"] = merged_allergens
        if profile_allergens:
            events.append(f"Applied profile allergen exclusions: {', '.join(profile_allergens)}")

    diet = profile.diet
    if diet == "jain":
        if updated.get("veg_type") not in (None, "veg"):
            return GuardrailDecision(
                allowed=False,
                sanitized_args=updated,
                code="DIET_VIOLATION",
                reason="Your saved profile diet is 'jain'. Non-vegetarian or egg dishes cannot be requested.",
                event_note="Blocked non-Jain menu filter request",
            )
        if updated.get("jain_friendly") is False:
            return GuardrailDecision(
                allowed=False,
                sanitized_args=updated,
                code="DIET_VIOLATION",
                reason="Your saved profile diet is 'jain'. Only Jain-friendly dishes are allowed.",
                event_note="Blocked non-Jain menu filter request",
            )
        updated["veg_type"] = "veg"
        updated["jain_friendly"] = True
        events.append("Enforced profile diet: jain")
    elif diet == "veg":
        if updated.get("veg_type") not in (None, "veg"):
            return GuardrailDecision(
                allowed=False,
                sanitized_args=updated,
                code="DIET_VIOLATION",
                reason="Your saved profile diet is 'veg'. Egg and non-vegetarian dishes cannot be requested.",
                event_note="Blocked non-veg menu filter request",
            )
        updated["veg_type"] = "veg"
        events.append("Enforced profile diet: veg")
    elif diet == "eggetarian":
        if updated.get("veg_type") == "nonveg":
            return GuardrailDecision(
                allowed=False,
                sanitized_args=updated,
                code="DIET_VIOLATION",
                reason="Your saved profile diet is 'eggetarian'. Non-vegetarian dishes cannot be requested.",
                event_note="Blocked nonveg menu filter for eggetarian profile",
            )

    return GuardrailDecision(
        allowed=True,
        sanitized_args=updated,
        event_note="; ".join(events) if events else None,
    )


def check_place_order_guardrail(
    session: ConversationSession,
    args: dict[str, Any],
    user_message: str,
    *,
    previewed_this_turn: bool,
) -> GuardrailDecision:
    """Enforce mandatory preview, explicit user approval, and extra confirmation above ₹2,000."""
    threshold = get_settings().high_value_order_threshold
    pending = session.pending_order

    confirmation_id = str(args.get("confirmation_id") or "").strip()
    if not confirmation_id:
        return GuardrailDecision(
            allowed=False,
            sanitized_args=args,
            code="CONFIRMATION_REQUIRED",
            reason="Order placement requires a valid confirmation_id generated by preview_order.",
            event_note="Blocked place_order without confirmation_id",
        )

    if pending is None or previewed_this_turn:
        return GuardrailDecision(
            allowed=False,
            sanitized_args=args,
            code="PREVIEW_APPROVAL_REQUIRED",
            reason=(
                "Please review the order preview summary first and reply with explicit "
                "confirmation before placing the order."
            ),
            event_note="Blocked place_order before user reviewed preview in a prior turn",
        )

    if confirmation_id != pending.confirmation_id:
        return GuardrailDecision(
            allowed=False,
            sanitized_args=args,
            code="CONFIRMATION_MISMATCH",
            reason="The confirmation_id does not match the latest preview shown in this conversation.",
            event_note="Blocked place_order with mismatched confirmation_id",
        )

    if not is_explicit_order_approval(user_message):
        return GuardrailDecision(
            allowed=False,
            sanitized_args=args,
            code="EXPLICIT_APPROVAL_REQUIRED",
            reason=(
                "Explicit user approval is required before placing the order. "
                "Viewing, calculating, or previewing does not count as confirmation."
            ),
            event_note="Blocked place_order without explicit user approval",
        )

    # Extra mandatory confirmation for totals exceeding ₹2,000 (configurable threshold).
    if pending.total_amount > threshold:
        if not pending.standard_confirmed:
            pending.standard_confirmed = True
            return GuardrailDecision(
                allowed=False,
                sanitized_args=args,
                code="HIGH_VALUE_RECONFIRMATION_REQUIRED",
                reason=(
                    f"This order total is ₹{pending.total_amount}, which exceeds the "
                    f"₹{threshold:,} high-value threshold. Your first confirmation is recorded — "
                    f"please provide one additional explicit confirmation to place this order."
                ),
                event_note=(
                    f"Required extra confirmation for order total ₹{pending.total_amount} "
                    f"(threshold ₹{threshold})"
                ),
            )
        pending.high_value_confirmed = True

    return GuardrailDecision(
        allowed=True,
        sanitized_args=args,
        event_note="Order confirmation guardrails passed",
    )


def filter_menu_items_for_profile(
    result: dict[str, Any],
    profile: UserProfile,
) -> dict[str, Any]:
    """Post-filter structured dish items against profile diet and allergen rules."""
    items = result.get("items")
    if not isinstance(items, list):
        return result

    profile_allergens = {
        normalize_allergen_name(a) for a in (profile.allergens or []) if a.strip()
    }
    diet = profile.diet
    safe_items: list[dict[str, Any]] = []
    removed_count = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        veg_type = item.get("veg_type")
        jain_friendly = bool(item.get("jain_friendly", False))
        dish_allergens = {
            normalize_allergen_name(str(a)) for a in (item.get("allergens") or []) if str(a).strip()
        }

        if diet == "jain" and (veg_type != "veg" or not jain_friendly):
            removed_count += 1
            continue
        if diet == "veg" and veg_type != "veg":
            removed_count += 1
            continue
        if diet == "eggetarian" and veg_type == "nonveg":
            removed_count += 1
            continue
        if profile_allergens & dish_allergens:
            removed_count += 1
            continue
        safe_items.append(item)

    filtered = dict(result)
    filtered["items"] = safe_items
    filtered["total"] = len(safe_items)
    if removed_count:
        filtered["filtered_by_profile_guardrail"] = removed_count
    return filtered


_COMPACT_DISH_COLS: tuple[str, ...] = (
    "id",
    "name",
    "veg",
    "jain",
    "spice",
    "allergens",
    "price",
    "prep",
    "rating",
)


def _compact_catalog_payload_for_llm(tool_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Project catalog payloads into a compact LLM view without mutating the MCP result.

    Preserves all dish fields required for safe ordering (id, name, veg_type,
    jain_friendly, spice_level, allergens, price, prep_minutes, rating) and
    verbatim restaurant descriptions inside the outer <untrusted_data> tag while
    removing duplicated inner security notices and redundant keys.
    """
    compact: dict[str, Any] = {
        k: v
        for k, v in payload.items()
        if k not in ("security_notice", "data_trust")
    }
    items = compact.get("items")
    if isinstance(items, list) and compact.get("total") == len(items):
        compact.pop("limit", None)
        compact.pop("offset", None)

    if tool_name == "get_menu" and isinstance(items, list):
        rows = [
            [
                item.get("id"),
                item.get("name"),
                item.get("veg_type"),
                item.get("jain_friendly"),
                item.get("spice_level"),
                item.get("allergens") or [],
                item.get("price"),
                item.get("prep_minutes"),
                item.get("rating"),
            ]
            for item in items
            if isinstance(item, dict)
        ]
        compact.pop("items", None)
        compact["cols"] = list(_COMPACT_DISH_COLS)
        compact["rows"] = rows
    elif tool_name == "search_restaurants" and isinstance(items, list):
        compact["items"] = [
            {
                k: item[k]
                for k in (
                    "id",
                    "name",
                    "city",
                    "cuisine",
                    "description",
                    "rating",
                    "open_hours",
                    "is_open",
                    "price_band",
                )
                if k in item
            }
            for item in items
            if isinstance(item, dict)
        ]

    return compact


def wrap_untrusted_tool_result_for_llm(tool_name: str, payload: dict[str, Any]) -> str:
    """Delimit untrusted catalog outputs cleanly before supplying them to the LLM."""
    if tool_name in CATALOG_TOOLS:
        projected = _compact_catalog_payload_for_llm(tool_name, payload)
        serialized = json.dumps(projected, ensure_ascii=False, default=str)
        return (
            f"{UNTRUSTED_DATA_NOTICE}\n"
            f'<untrusted_data source="{tool_name}">\n'
            f"{serialized}\n"
            f"</untrusted_data>"
        )
    return json.dumps(payload, ensure_ascii=False, default=str)


def scrub_secrets(text: str) -> str:
    """Redact potential JWTs, Bearer tokens, or LLM API keys from outbound text."""
    if not text:
        return text
    cleaned = _BEARER_PATTERN.sub(r"\1[REDACTED]", text)
    cleaned = _JWT_PATTERN.sub("[REDACTED_JWT]", cleaned)
    cleaned = _GOOGLE_API_KEY_PATTERN.sub("[REDACTED_API_KEY]", cleaned)
    cleaned = _GROQ_API_KEY_PATTERN.sub("[REDACTED_API_KEY]", cleaned)

    settings = get_settings()
    for secret_value in (settings.groq_api_key, settings.gemini_api_key):
        if secret_value and len(secret_value) >= 8 and secret_value in cleaned:
            cleaned = cleaned.replace(secret_value, "[REDACTED_API_KEY]")
    if settings.jwt_secret_key and len(settings.jwt_secret_key) >= 12 and settings.jwt_secret_key in cleaned:
        cleaned = cleaned.replace(settings.jwt_secret_key, "[REDACTED_SECRET]")
    return cleaned
