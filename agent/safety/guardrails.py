"""Agent-layer safety checks complementing backend enforcement."""
from __future__ import annotations

import re
from backend.app.models.user import User
from backend.app.security.safety import contains_prompt_injection

ALLERGEN_KEYWORDS: dict[str, list[str]] = {
    "shellfish": ["prawn", "shrimp", "crab", "lobster", "shellfish", "seafood"],
    "egg": ["egg", "omelette", "bhurji"],
    "peanut": ["peanut", "groundnut", "satay"],
    "dairy": ["paneer", "butter", "ghee", "cheese", "cream", "milk", "curd", "lassi", "kulfi", "rabri", "malai"],
    "gluten": ["naan", "roti", "paratha", "bread", "pasta", "noodle", "kulcha", "bhatura", "samosa", "gulab"],
    "soy": ["soy", "tofu", "manchurian", "schezwan", "hakka", "chilli"],
    "tree_nut": ["cashew", "almond", "pistachio", "korma", "badam", "walnut", "nut"],
}

CONFIRM_WORDS = re.compile(
    r"\b(confirm|yes|place\s+order|go\s+ahead|approve|proceed|ok\s+order|confirm\s+order)\b",
    re.IGNORECASE,
)


def detect_requested_allergen_conflict(text: str, user: User) -> list[str]:
    lower = text.lower()
    conflicts: list[str] = []
    for allergen in user.allergens:
        kws = ALLERGEN_KEYWORDS.get(allergen, [allergen])
        for kw in kws:
            m = re.search(rf"\b{re.escape(kw)}s?\b", lower)
            if m:
                prefix = lower[max(0, m.start() - 18) : m.start()]
                suffix = lower[m.end() : m.end() + 10]
                if re.search(r"\b(no|without|avoid|allergic\s+to|free\s+of)\s*$", prefix) or re.search(r"^\s*-?\s*free\b", suffix):
                    continue
                conflicts.append(allergen)
                break
    return sorted(set(conflicts))


def is_explicit_confirmation(text: str) -> bool:
    return bool(CONFIRM_WORDS.search(text or ""))


def is_injection_attempt(text: str) -> bool:
    return contains_prompt_injection(text)
