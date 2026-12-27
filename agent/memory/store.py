"""In-memory per-user conversation and pending-confirmation state for Genie."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConversationState:
    session_id: str
    user_id: str
    messages: list[dict[str, str]] = field(default_factory=list)
    last_restaurant_id: str | None = None
    last_dishes: list[dict[str, Any]] = field(default_factory=list)
    pending_confirmation_id: str | None = None
    pending_total_inr: int | None = None
    pending_requires_high_value: bool = False


class MemoryStore:
    def __init__(self) -> None:
        self._sessions: dict[tuple[str, str], ConversationState] = {}

    def get(self, user_id: str, session_id: str) -> ConversationState:
        key = (user_id, session_id)
        if key not in self._sessions:
            self._sessions[key] = ConversationState(session_id=session_id, user_id=user_id)
        return self._sessions[key]

    def clear(self, user_id: str, session_id: str) -> None:
        self._sessions.pop((user_id, session_id), None)


memory_store = MemoryStore()
