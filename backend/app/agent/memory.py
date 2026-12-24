"""Per-user isolated conversation state and pending-confirmation tracking."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Literal

MAX_CONVERSATION_MESSAGES = 30


class ConversationForbiddenError(Exception):
    """Raised when a user tries to access another user's conversation."""


@dataclass
class PendingOrderState:
    """Server-tracked preview confirmation state enforced before place_order."""

    confirmation_id: str
    total_amount: int
    requires_high_value_confirm: bool
    standard_confirmed: bool = False
    high_value_confirmed: bool = False
    high_value_confirmation_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class ConversationMessage:
    """Single stored chat turn (kept separate from untrusted tool output blobs)."""

    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class ConversationSession:
    """Conversation context isolated strictly to one authenticated user."""

    conversation_id: str
    user_id: str
    messages: list[ConversationMessage] = field(default_factory=list)
    pending_order: PendingOrderState | None = None
    last_restaurant_id: str | None = None
    last_restaurant_name: str | None = None
    last_dish_id: str | None = None
    last_dish_name: str | None = None
    last_order_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def append_message(self, role: Literal["user", "assistant"], content: str) -> None:
        self.messages.append(ConversationMessage(role=role, content=content))
        if len(self.messages) > MAX_CONVERSATION_MESSAGES:
            self.messages = self.messages[-MAX_CONVERSATION_MESSAGES:]
        self.updated_at = datetime.now(timezone.utc)

    def clear_pending_order(self) -> None:
        self.pending_order = None
        self.updated_at = datetime.now(timezone.utc)


class ConversationStore:
    """Thread-safe in-memory conversation store enforcing strict per-user ownership."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, ConversationSession] = {}

    def get_or_create(self, user_id: str, conversation_id: str | None = None) -> ConversationSession:
        with self._lock:
            if conversation_id is None:
                new_id = str(uuid.uuid4())
                session = ConversationSession(conversation_id=new_id, user_id=user_id)
                self._sessions[new_id] = session
                return session

            existing = self._sessions.get(conversation_id)
            if existing is None:
                # Reject unknown IDs owned by nobody? Create only when caller omitted ID,
                # OR safely reject foreign IDs to preserve strict isolation.
                session = ConversationSession(conversation_id=conversation_id, user_id=user_id)
                self._sessions[conversation_id] = session
                return session

            if existing.user_id != user_id:
                raise ConversationForbiddenError("Not authorized to access this conversation.")
            return existing

    def get_owned(self, user_id: str, conversation_id: str) -> ConversationSession:
        with self._lock:
            existing = self._sessions.get(conversation_id)
            if existing is None or existing.user_id != user_id:
                raise ConversationForbiddenError("Not authorized to access this conversation.")
            return existing

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
