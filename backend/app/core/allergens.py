"""Shared allergen alias normalization helpers for profile, eval, and cart checks."""

from __future__ import annotations

import re

_WHITESPACE_RE = re.compile(r"\s+")

# Map common plural/synonym allergen names to canonical singular dataset values.
ALLERGEN_ALIASES: dict[str, str] = {
    "peanuts": "peanut",
    "peanut": "peanut",
    "tree nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree_nut": "tree_nut",
    "eggs": "egg",
    "egg": "egg",
    "milk": "dairy",
    "dairy": "dairy",
    "wheat": "gluten",
    "gluten": "gluten",
    "shellfish": "shellfish",
    "soy": "soy",
    "soya": "soy",
}


def normalize_allergen_name(raw: str) -> str:
    """Normalize a single allergen string to lowercase canonical dataset form."""
    cleaned = _WHITESPACE_RE.sub(" ", raw.strip().lower())
    return ALLERGEN_ALIASES.get(cleaned, cleaned)


def normalize_allergen_list(
    values: list[str],
    *,
    max_items: int = 20,
    max_length: int = 50,
) -> list[str]:
    """Validate, canonicalize, and deduplicate a list of allergen names preserving order."""
    if len(values) > max_items:
        raise ValueError(f"At most {max_items} allergen entries are allowed.")

    normalized: list[str] = []
    seen: set[str] = set()
    for item in values:
        if not isinstance(item, str):
            raise ValueError("Each allergen must be a string.")
        cleaned = _WHITESPACE_RE.sub(" ", item.strip().lower())
        if not cleaned:
            raise ValueError("Allergen entries must not be empty or blank.")
        if len(cleaned) > max_length:
            raise ValueError(f"Each allergen entry must be at most {max_length} characters.")
        canonical = ALLERGEN_ALIASES.get(cleaned, cleaned)
        if canonical not in seen:
            seen.add(canonical)
            normalized.append(canonical)
    return normalized
