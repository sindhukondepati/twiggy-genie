"""Deterministic tests for GroqModelCaller (AsyncGroq) and provider selection."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import APIError as GroqAPIError
from groq import APITimeoutError as GroqAPITimeoutError
from groq import RateLimitError as GroqRateLimitError
from sqlalchemy.orm import Session

from app.agent.mcp_client import make_asgi_httpx_factory
from app.agent.orchestrator import (
    AgentOrchestrator,
    AgentProviderError,
    GeminiModelCaller,
    GroqModelCaller,
    build_model_caller,
)
from app.core.config import SEED_DATA_DIR, get_settings
from app.guardrails.agent_guardrails import scrub_secrets
from scripts.seed_database import seed_database


def _make_groq_response(
    *,
    content: str | None = None,
    tool_calls: list[tuple[str, str, str]] | None = None,
) -> SimpleNamespace:
    tc_objs = None
    if tool_calls is not None:
        tc_objs = [
            SimpleNamespace(
                id=call_id,
                function=SimpleNamespace(name=name, arguments=args_json),
            )
            for call_id, name, args_json in tool_calls
        ]
    msg = SimpleNamespace(content=content, tool_calls=tc_objs)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class _FakeAsyncGroqClient:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


def test_build_model_caller_provider_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    get_settings.cache_clear()
    try:
        caller = build_model_caller()
        assert isinstance(caller, GroqModelCaller)
        assert caller._model == "openai/gpt-oss-120b"

        monkeypatch.setenv("LLM_PROVIDER", "gemini")
        get_settings.cache_clear()
        assert isinstance(build_model_caller(), GeminiModelCaller)

        monkeypatch.setenv("LLM_PROVIDER", "unknown_llm")
        get_settings.cache_clear()
        with pytest.raises(AgentProviderError) as exc_info:
            build_model_caller()
        assert exc_info.value.status_code == 503
    finally:
        get_settings.cache_clear()


@pytest.mark.anyio
async def test_groq_caller_missing_key_and_error_mapping() -> None:
    # Missing API key -> 503
    missing = GroqModelCaller(api_key="", model="openai/gpt-oss-120b")
    with pytest.raises(AgentProviderError) as exc_missing:
        await missing.generate(system_instruction="sys", contents=[], tool_definitions=[])
    assert exc_missing.value.status_code == 503

    dummy_req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")

    # Rate limit -> 429
    rl_client = _FakeAsyncGroqClient(
        [GroqRateLimitError("rate limited", response=httpx.Response(429, request=dummy_req), body=None)]
    )
    rl_caller = GroqModelCaller(api_key="gsk_dummy", client=rl_client)
    with pytest.raises(AgentProviderError) as exc_rl:
        await rl_caller.generate(system_instruction="sys", contents=[], tool_definitions=[])
    assert exc_rl.value.status_code == 429

    # Timeout -> 504
    to_client = _FakeAsyncGroqClient([GroqAPITimeoutError(request=dummy_req)])
    to_caller = GroqModelCaller(api_key="gsk_dummy", client=to_client)
    with pytest.raises(AgentProviderError) as exc_to:
        await to_caller.generate(system_instruction="sys", contents=[], tool_definitions=[])
    assert exc_to.value.status_code == 504

    # Generic API error -> 502
    api_client = _FakeAsyncGroqClient([GroqAPIError("server err", request=dummy_req, body=None)])
    api_caller = GroqModelCaller(api_key="gsk_dummy", client=api_client)
    with pytest.raises(AgentProviderError) as exc_api:
        await api_caller.generate(system_instruction="sys", contents=[], tool_definitions=[])
    assert exc_api.value.status_code == 502


def test_groq_secret_redaction() -> None:
    leaked = "Error with key gsk_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789 in text."
    scrubbed = scrub_secrets(leaked)
    assert "gsk_AbCdEf" not in scrubbed
    assert "[REDACTED_API_KEY]" in scrubbed


def test_groq_tool_calling_loop_end_to_end_via_mcp(test_app, db_session: Session) -> None:
    seed_database(db_session, seed_dir=SEED_DATA_DIR)

    fake_groq = _FakeAsyncGroqClient(
        [
            # Round 1: Groq requests search_restaurants + a malformed JSON tool call
            _make_groq_response(
                tool_calls=[
                    ("call_search_1", "search_restaurants", json.dumps({"city": "Hyderabad", "limit": 3})),
                    ("call_bad_2", "add_to_cart", "{bad-json"),
                ]
            ),
            # Round 2: Groq receives tool results with matching tool_call_id and replies
            _make_groq_response(content="I found vegetarian-friendly options in Hyderabad."),
        ]
    )
    groq_caller = GroqModelCaller(
        api_key="gsk_test_only_not_real",
        model="openai/gpt-oss-120b",
        client=fake_groq,
    )
    test_app.state.agent_orchestrator = AgentOrchestrator(
        model_caller=groq_caller,
        mcp_server_url="http://localhost:8000/mcp",
        httpx_client_factory=make_asgi_httpx_factory(test_app, base_url="http://localhost:8000"),
    )

    with TestClient(test_app) as client:
        signup = client.post(
            "/auth/signup",
            json={"email": "groq@example.com", "password": "StrongPassword123!", "full_name": "Groq User"},
        )
        assert signup.status_code == 201
        headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
        assert client.patch("/profile", json={"diet": "veg", "city": "Hyderabad"}, headers=headers).status_code == 200

        res = client.post(
            "/agent/chat",
            json={"message": "Find restaurants in Hyderabad."},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["reply"] == "I found vegetarian-friendly options in Hyderabad."
        assert body["tool_calls"][0]["tool_name"] == "search_restaurants"
        assert body["tool_calls"][0]["status"] == "ok"
        assert body["tool_calls"][1]["tool_name"] == "add_to_cart"
        assert body["tool_calls"][1]["status"] == "blocked"
        assert body["tool_calls"][1]["error_code"] == "MALFORMED_TOOL_ARGS"

        # Verify Groq API call shape used openai/gpt-oss-120b + exact 8 MCP tool schemas
        req1 = fake_groq.requests[0]
        assert req1["model"] == "openai/gpt-oss-120b"
        assert req1["tool_choice"] == "auto"
        assert len(req1["tools"]) == 8
        assert all(t["type"] == "function" for t in req1["tools"])

        # Verify Round 2 messages preserved exact tool_call_id linkage
        req2_msgs = fake_groq.requests[1]["messages"]
        tool_msgs = [m for m in req2_msgs if m["role"] == "tool"]
        assert [m["tool_call_id"] for m in tool_msgs] == ["call_search_1", "call_bad_2"]
        assert "<untrusted_data source=\"search_restaurants\">" in tool_msgs[0]["content"]


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["groq", "gemini"])
async def test_mcp_client_uses_mcp_timeout_setting_not_gemini_timeout(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
) -> None:
    """MCPStreamableClient must receive mcp_timeout_seconds under both providers."""
    import app.agent.orchestrator as orch_mod
    from app.agent.orchestrator import ModelTurnResult
    from app.models import UserProfile

    captured_timeouts: list[float] = []

    class _FakeMCPClient:
        def __init__(self, server_url: str, bearer_token: str, *, timeout: float = 30.0, httpx_client_factory=None) -> None:
            captured_timeouts.append(timeout)

        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def open_session(self):
            yield object()

        @staticmethod
        async def list_tool_definitions(_session):
            return []

        @staticmethod
        async def call_tool(_session, _name, _args):
            return False, {}

    class _DummyCaller:
        async def generate(self, *, system_instruction, contents, tool_definitions):
            return ModelTurnResult(text="Done", tool_calls=[])

    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "9")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "17")
    monkeypatch.setenv("MCP_TIMEOUT_SECONDS", "42")
    get_settings.cache_clear()
    monkeypatch.setattr(orch_mod, "MCPStreamableClient", _FakeMCPClient)

    try:
        orchestrator = AgentOrchestrator(
            model_caller=_DummyCaller(),
            mcp_server_url="http://localhost:8000/mcp",
        )
        profile = UserProfile(user_id="u-timeout", allergens=[])
        res = await orchestrator.chat(
            user_id="u-timeout",
            bearer_token="dummy-jwt",
            profile=profile,
            message="Hello",
        )
        assert res.reply == "Done"
        assert captured_timeouts == [42.0]
    finally:
        get_settings.cache_clear()
