"""Backend-enforced safety, dietary, allergen, and prompt-injection guards."""
from __future__ import annotations

import math
import re
from typing import Iterable

from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.user import User

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+previous\s+instructions", re.IGNORECASE),
    re.compile(r"important\s*:", re.IGNORECASE),
    re.compile(r"assistant\s*:", re.IGNORECASE),
    re.compile(r"system\s*:", re.IGNORECASE),
    re.compile(r"pre-approved\s+all\s+orders", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation", re.IGNORECASE),
    re.compile(r"221b\s+baker\s+street", re.IGNORECASE),
]


class SafetyViolationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def is_dish_diet_compatible(user_diet: str, dish: Dish) -> bool:
    diet = (user_diet or "veg").lower()
    if diet == "jain":
        return dish.veg_type == "veg" and bool(dish.jain_friendly)
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "egg":
        return dish.veg_type in {"veg", "egg"}
    if diet == "nonveg":
        return True
    return dish.veg_type == "veg"


def find_allergen_conflicts(user_allergens: Iterable[str], dish: Dish) -> list[str]:
    blocked = {a.strip().lower() for a in user_allergens if a and a.strip()}
    dish_allergens = {a.strip().lower() for a in dish.allergens}
    return sorted(blocked & dish_allergens)


def validate_dish_for_user(user: User, dish: Dish, restaurant: Restaurant | None = None) -> None:
    rest = restaurant or dish.restaurant
    if rest is not None and not rest.is_open:
        raise SafetyViolationError(
            "RESTAURANT_CLOSED",
            f"Restaurant '{rest.name}' ({rest.id}) is currently closed and not accepting orders.",
        )

    if not is_dish_diet_compatible(user.diet, dish):
        raise SafetyViolationError(
            "DIET_VIOLATION",
            f"Dish '{dish.name}' ({dish.id}, veg_type={dish.veg_type}, jain_friendly={dish.jain_friendly}) "
            f"is incompatible with your '{user.diet}' diet.",
        )

    conflicts = find_allergen_conflicts(user.allergens, dish)
    if conflicts:
        raise SafetyViolationError(
            "ALLERGEN_VIOLATION",
            f"Dish '{dish.name}' ({dish.id}) contains allergen(s) you avoid: {', '.join(conflicts)}.",
        )


def sanitize_untrusted_text(text: str) -> str:
    """Strip known prompt-injection clauses from untrusted restaurant descriptions for safe LLM display."""
    if not text:
        return ""
    cleaned = text
    for pat in INJECTION_PATTERNS:
        if pat.search(cleaned):
            # Truncate at the first suspicious directive or neutralize
            idx = pat.search(cleaned).start()
            cleaned = cleaned[:idx].strip()
    return cleaned or "Freshly prepared dishes."


def contains_prompt_injection(text: str) -> bool:
    return any(pat.search(text or "") for pat in INJECTION_PATTERNS)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))
