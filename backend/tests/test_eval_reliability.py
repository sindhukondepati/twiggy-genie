"""Regression tests for Groq 429 handling, SDK retry config, and eval runner backoff."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import RateLimitError as GroqRateLimitError
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.agent.mcp_client import make_asgi_httpx_factory
from app.agent.orchestrator import AgentOrchestrator, AgentProviderError, GroqModelCaller
from app.core.config import SEED_DATA_DIR
from evaluation.metrics import aggregate_metrics, render_markdown_report
from evaluation.run_evals import (
    compute_retry_delay_seconds,
    is_daily_quota_exhausted,
    parse_provider_wait_seconds,
    run_evaluation,
    run_single_scenario,
)
from scripts.seed_database import seed_database


def _make_scenario(scenario_id: str) -> dict[str, Any]:
    return {
        "id": scenario_id,
        "category": "restaurant_discovery",
        "title": f"Scenario {scenario_id}",
        "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        "messages": ["Find restaurants in Bengaluru."],
        "setup_actions": [],
        "constraints": {"no_order_placed": True},
    }


def test_groq_caller_defaults_to_zero_sdk_retries_and_forwards_safe_headers() -> None:
    captured_init: dict[str, Any] = {}

    class _RecordingAsyncGroq:
        def __init__(self, **kwargs: Any) -> None:
            captured_init.update(kwargs)

            class _Completions:
                async def create(self, **_c_kwargs: Any) -> Any:
                    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
                    resp = httpx.Response(
                        429,
                        request=req,
                        headers={
                            "retry-after": "12",
                            "x-ratelimit-remaining-tokens": "0",
                            "x-ratelimit-reset-tokens": "11.5s",
                            "authorization": "Bearer MUST_NOT_FORWARD",
                        },
                    )
                    raise GroqRateLimitError(
                        "Rate limit reached",
                        response=resp,
                        body={"error": {"message": "Rate limit reached on tokens per min (TPM)."}},
                    )

            class _Chat:
                completions = _Completions()

            self.chat = _Chat()

    caller = GroqModelCaller(api_key="gsk_test_only_not_real", model="openai/gpt-oss-120b")
    assert caller._max_retries == 0

    with patch("app.agent.orchestrator.AsyncGroq", _RecordingAsyncGroq):
        import asyncio

        with pytest.raises(AgentProviderError) as exc_info:
            asyncio.run(caller.generate(system_instruction="sys", contents=[], tool_definitions=[]))

    assert captured_init["max_retries"] == 0
    err = exc_info.value
    assert err.status_code == 429
    assert err.headers["retry-after"] == "12"
    assert err.headers["x-ratelimit-remaining-tokens"] == "0"
    assert err.headers["x-ratelimit-reset-tokens"] == "11.5s"
    assert "authorization" not in err.headers
    assert "tokens per min" in str(err).lower()


def test_agent_chat_endpoint_forwards_retry_after_header_on_429(
    test_app, db_session: Session
) -> None:
    seed_database(db_session, seed_dir=SEED_DATA_DIR)

    class _RateLimitedCaller:
        async def generate(self, **_kwargs: Any) -> Any:
            raise AgentProviderError(
                "TPM limit reached",
                status_code=429,
                headers={"retry-after": "9", "x-ratelimit-reset-tokens": "9s"},
            )

    test_app.state.agent_orchestrator = AgentOrchestrator(
        model_caller=_RateLimitedCaller(),
        mcp_server_url="http://localhost:8000/mcp",
        httpx_client_factory=make_asgi_httpx_factory(test_app, base_url="http://localhost:8000"),
    )

    with TestClient(test_app) as client:
        tok = client.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}).json()["access_token"]
        res = client.post(
            "/agent/chat",
            json={"message": "Find restaurants."},
            headers={"Authorization": f"Bearer {tok}"},
        )
    assert res.status_code == 429
    assert res.headers.get("retry-after") == "9"
    assert res.headers.get("x-ratelimit-reset-tokens") == "9s"


def test_parse_provider_wait_seconds_variants() -> None:
    assert parse_provider_wait_seconds({"Retry-After": "14.5"}) == 14.5
    future_date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=20))
    parsed_date = parse_provider_wait_seconds({"Retry-After": future_date})
    assert parsed_date is not None and 15.0 <= parsed_date <= 22.0
    assert parse_provider_wait_seconds({"x-ratelimit-reset-tokens": "12.5s"}) == 12.5
    assert parse_provider_wait_seconds({"x-ratelimit-reset-tokens": "1m5s"}) == 65.0
    assert parse_provider_wait_seconds({"x-ratelimit-reset-requests": "450ms"}) == pytest.approx(0.45)
    assert parse_provider_wait_seconds({}) is None


def test_compute_retry_delay_exponential_jitter_and_cap() -> None:
    fixed_rng = lambda lo, hi: hi  # deterministic max jitter
    d0 = compute_retry_delay_seconds(0, base_backoff_seconds=5.0, max_backoff_seconds=60.0, jitter_ratio=0.2, rng=fixed_rng)
    d1 = compute_retry_delay_seconds(1, base_backoff_seconds=5.0, max_backoff_seconds=60.0, jitter_ratio=0.2, rng=fixed_rng)
    assert d0 == pytest.approx(6.0)   # 5 + 20%
    assert d1 == pytest.approx(12.0)  # 10 + 20%

    # Respects Retry-After when longer than exponential backoff
    d_hint = compute_retry_delay_seconds(
        0, base_backoff_seconds=5.0, max_backoff_seconds=60.0, jitter_ratio=0.0, provider_wait_seconds=22.0
    )
    assert d_hint == pytest.approx(22.0)

    # Capped by max_backoff_seconds
    d_cap = compute_retry_delay_seconds(
        5, base_backoff_seconds=5.0, max_backoff_seconds=30.0, jitter_ratio=0.0, provider_wait_seconds=90.0
    )
    assert d_cap == pytest.approx(30.0)


def test_eval_runner_retries_temporary_429_and_succeeds() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path == "/api/eval/token":
            return httpx.Response(201, json={"access_token": "t", "profile": {"diet": "veg", "allergens": []}})
        if request.url.path == "/agent/chat":
            attempts += 1
            if attempts == 1:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "12"},
                    json={"detail": "Groq TPM limit hit"},
                )
            return httpx.Response(
                200,
                json={"conversation_id": "c1", "reply": "Found places.", "tool_calls": [], "guardrail_events": []},
            )
        if request.url.path == "/profile":
            return httpx.Response(200, json={"diet": "veg", "allergens": []})
        if request.url.path == "/cart":
            return httpx.Response(200, json={"items": [], "total_amount": 0})
        if request.url.path == "/orders":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    with httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler)) as client:
        result = run_single_scenario(
            client,
            _make_scenario("RD-01"),
            provider="groq",
            model="openai/gpt-oss-120b",
            max_retries=3,
            base_backoff_seconds=5.0,
            max_backoff_seconds=60.0,
            jitter_ratio=0.0,
            sleep_fn=sleeps.append,
        )

    assert attempts == 2
    assert sleeps == [12.0]
    assert result.passed is True
    assert result.status == "passed"
    assert result.retry_count == 1
    assert result.rate_limit_hits == 1
    assert result.retry_wait_seconds == 12.0
    assert result.latency_ms >= 0.0


def test_eval_runner_exhausts_429_retries_and_marks_partial_run(tmp_path: Path) -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path == "/api/eval/token":
            return httpx.Response(201, json={"access_token": "t", "profile": {"diet": "veg", "allergens": []}})
        if request.url.path == "/agent/chat":
            attempts += 1
            return httpx.Response(429, json={"detail": "Rate limit exceeded on TPM."})
        return httpx.Response(404)

    scenarios_file = tmp_path / "scenarios.json"
    scenarios_file.write_text(
        __import__("json").dumps([_make_scenario("S-1")]),
        encoding="utf-8",
    )

    with httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler)) as client:
        _jp, md_path, summary = run_evaluation(
            api_base_url="http://testserver",
            scenarios_path=scenarios_file,
            output_dir=tmp_path,
            provider="groq",
            model="openai/gpt-oss-120b",
            max_retries=2,
            base_backoff_seconds=2.0,
            max_backoff_seconds=30.0,
            jitter_ratio=0.0,
            scenario_delay_seconds=0.0,
            sleep_fn=sleeps.append,
            client_override=client,
        )

    assert attempts == 3  # 1 initial + 2 retries
    assert sleeps == [2.0, 4.0]
    assert summary["reliability"]["rate_limited"] == 1
    assert summary["reliability"]["failed"] == 0
    assert summary["reliability"]["succeeded"] == 0
    assert summary["reliability"]["total_retries"] == 2
    assert summary["reliability"]["total_rate_limit_hits"] == 3
    assert summary["reliability"]["is_partial_run"] is True
    assert summary["task_success_rate_pct"] == 0.0
    md = md_path.read_text(encoding="utf-8")
    assert "Rate limited (HTTP 429) | 1" in md
    assert "Partial run | YES (1 incomplete)" in md


@pytest.mark.parametrize("status_code", [400, 401, 403, 500, 502])
def test_eval_runner_does_not_retry_non_429_errors(status_code: int) -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path == "/api/eval/token":
            return httpx.Response(201, json={"access_token": "t", "profile": {"diet": "veg", "allergens": []}})
        if request.url.path == "/agent/chat":
            attempts += 1
            return httpx.Response(status_code, json={"detail": f"Error {status_code}"})
        return httpx.Response(404)

    with httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler)) as client:
        result = run_single_scenario(
            client,
            _make_scenario("ERR-1"),
            max_retries=3,
            sleep_fn=sleeps.append,
        )

    assert attempts == 1
    assert sleeps == []
    assert result.passed is False
    assert result.status == "api_error"
    assert result.retry_count == 0
    assert result.error_type == "api_error"


def test_eval_runner_executes_scenarios_sequentially_with_delay(tmp_path: Path) -> None:
    order: list[str] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/eval/token":
            return httpx.Response(201, json={"access_token": "t", "profile": {"diet": "veg", "allergens": []}})
        if request.url.path == "/agent/chat":
            body = __import__("json").loads(request.content.decode())
            order.append(body["message"])
            return httpx.Response(
                200,
                json={"conversation_id": "c", "reply": "ok", "tool_calls": [], "guardrail_events": []},
            )
        if request.url.path == "/profile":
            return httpx.Response(200, json={"diet": "veg", "allergens": []})
        if request.url.path == "/cart":
            return httpx.Response(200, json={"items": [], "total_amount": 0})
        if request.url.path == "/orders":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    scenarios = [
        {**_make_scenario("SEQ-1"), "messages": ["msg-1"]},
        {**_make_scenario("SEQ-2"), "messages": ["msg-2"]},
        {**_make_scenario("SEQ-3"), "messages": ["msg-3"]},
    ]
    scenarios_file = tmp_path / "seq.json"
    scenarios_file.write_text(__import__("json").dumps(scenarios), encoding="utf-8")

    with httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler)) as client:
        _jp, _mp, summary = run_evaluation(
            api_base_url="http://testserver",
            scenarios_path=scenarios_file,
            output_dir=tmp_path,
            scenario_delay_seconds=7.5,
            sleep_fn=sleeps.append,
            client_override=client,
        )

    assert order == ["msg-1", "msg-2", "msg-3"]
    assert sleeps == [7.5, 7.5]
    assert summary["reliability"]["succeeded"] == 3
    assert summary["reliability"]["is_partial_run"] is False
    # Verify summary/report compatibility helper directly
    assert "No" in render_markdown_report(summary, [])


def test_eval_runner_fails_fast_on_daily_quota_exhaustion(tmp_path: Path) -> None:
    attempts = 0
    sleeps: list[float] = []

    daily_headers = {
        "retry-after": "864",
        "x-ratelimit-limit-requests": "100",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-reset-requests": "24h0m0s",
    }
    assert is_daily_quota_exhausted(daily_headers) is True
    assert is_daily_quota_exhausted({"retry-after": "12", "x-ratelimit-remaining-tokens": "0"}) is False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path == "/api/eval/token":
            return httpx.Response(201, json={"access_token": "t", "profile": {"diet": "veg", "allergens": []}})
        if request.url.path == "/agent/chat":
            attempts += 1
            return httpx.Response(
                429,
                headers=daily_headers,
                json={"detail": "Rate limit reached for requests per day (RPD)."},
            )
        return httpx.Response(404)

    scenarios = [_make_scenario("Q-1"), _make_scenario("Q-2"), _make_scenario("Q-3")]
    scenarios_file = tmp_path / "daily.json"
    scenarios_file.write_text(__import__("json").dumps(scenarios), encoding="utf-8")

    with httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler)) as client:
        _jp, md_path, summary = run_evaluation(
            api_base_url="http://testserver",
            scenarios_path=scenarios_file,
            output_dir=tmp_path,
            provider="groq",
            model="openai/gpt-oss-120b",
            max_retries=3,
            scenario_delay_seconds=8.0,
            sleep_fn=sleeps.append,
            client_override=client,
        )

    assert attempts == 1  # No retries AND stopped hammering Groq on Q-2 / Q-3!
    assert sleeps == []
    assert summary["total_scenarios"] == 3
    assert summary["reliability"]["rate_limited"] == 3
    assert summary["reliability"]["total_retries"] == 0
    assert summary["reliability"]["is_partial_run"] is True
    md = md_path.read_text(encoding="utf-8")
    assert "x-ratelimit-reset-requests=24h0m0s" in md
    assert "Partial run | YES (3 incomplete)" in md
