"""Pydantic schemas for authenticated AI agent chat endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentChatRequest(BaseModel):
    """Chat message payload sent by the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("message", mode="after")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be blank or whitespace only.")
        return cleaned


class AgentToolCallTrace(BaseModel):
    """Summary of a single MCP tool execution or guardrail block."""

    tool_name: str
    arguments: dict[str, Any]
    status: str  # "ok", "error", "blocked"
    error_code: str | None = None


class AgentUsageResponse(BaseModel):
    """Actual LLM token usage metadata reported by the provider (None when unavailable)."""

    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class AgentChatResponse(BaseModel):
    """Structured response returned by POST /agent/chat."""

    conversation_id: str
    reply: str
    tool_calls: list[AgentToolCallTrace] = Field(default_factory=list)
    requires_confirmation: bool = False
    confirmation_id: str | None = None
    requires_high_value_confirmation: bool = False
    guardrail_events: list[str] = Field(default_factory=list)
    usage: AgentUsageResponse | None = None


class ConversationMessageResponse(BaseModel):
    """Public representation of a stored conversation message."""

    role: str
    content: str
    timestamp: datetime


class ConversationDetailResponse(BaseModel):
    """Metadata and message history for an authenticated user's conversation."""

    conversation_id: str
    messages: list[ConversationMessageResponse]
    has_pending_order: bool
    pending_confirmation_id: str | None = None
    pending_total_amount: int | None = None
    requires_high_value_confirmation: bool = False
