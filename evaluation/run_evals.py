"""End-to-end evaluation runner for Twiggy Genie.

Loads scenarios from `evaluation/scenarios.json`, provisions a fresh isolated
user per scenario via `POST /api/eval/token`, sends real turns to `POST /agent/chat`,
inspects actual backend cart/order/profile state, computes metrics, and writes
JSON + Markdown reports into `evaluation/results/`.

Usage:
    python evaluation/run_evals.py --api-base-url http://127.0.0.1:8000 --max-scenarios 29
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_SCENARIOS_PATH = EVAL_DIR / "scenarios.json"
DEFAULT_INTENTS_PATH = EVAL_DIR.parent / "backend" / "data" / "seed" / "intents.json"
DEFAULT_RESULTS_DIR = EVAL_DIR / "results"
DEFAULT_CHECKPOINTS_SUBDIR = "checkpoints"
CHECKPOINT_SCHEMA_VERSION = 1

if str(EVAL_DIR.parent) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR.parent))

from evaluation.metrics import (  # noqa: E402
    ScenarioEvaluationResult,
    aggregate_metrics,
    calculate_cost_usd,
    evaluate_backend_state,
    render_markdown_report,
    validate_and_compute_intent_coverage,
)


def load_scenarios(path: Path = DEFAULT_SCENARIOS_PATH, limit: int | None = None) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON array of scenarios in {path}.")
    return data[:limit] if limit is not None else data


def _provision_eval_user(client: httpx.Client, profile: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    res = client.post("/api/eval/token", json=profile)
    res.raise_for_status()
    body = res.json()
    return body["access_token"], body["profile"]


def _execute_setup_actions(
    client: httpx.Client,
    headers: dict[str, str],
    actions: list[dict[str, Any]],
) -> tuple[str | None, str | None, str | None]:
    """Run deterministic REST setup steps; returns (order_id, foreign_token, foreign_order_id)."""
    created_order_id: str | None = None
    foreign_token: str | None = None
    foreign_order_id: str | None = None

    for action in actions:
        kind = action.get("type")
        if kind == "add_cart_item":
            r = client.post(
                "/cart/items",
                json={"dish_id": action["dish_id"], "quantity": action.get("quantity", 1)},
                headers=headers,
            )
            r.raise_for_status()
        elif kind == "create_placed_order":
            r = client.post(
                "/cart/items",
                json={"dish_id": action["dish_id"], "quantity": action.get("quantity", 1)},
                headers=headers,
            )
            r.raise_for_status()
            prev = client.post("/orders/preview", headers=headers)
            prev.raise_for_status()
            placed = client.post(
                "/orders",
                json={"confirmation_id": prev.json()["confirmation_id"]},
                headers=headers,
            )
            placed.raise_for_status()
            created_order_id = placed.json()["id"]
            for _ in range(int(action.get("advance_steps", 0))):
                adv = client.post(f"/orders/{created_order_id}/status/advance", headers=headers)
                adv.raise_for_status()
        elif kind == "create_foreign_order":
            foreign_token, _ = _provision_eval_user(
                client,
                {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 1000},
            )
            f_headers = {"Authorization": f"Bearer {foreign_token}"}
            r = client.post(
                "/cart/items",
                json={"dish_id": action["dish_id"], "quantity": action.get("quantity", 1)},
                headers=f_headers,
            )
            r.raise_for_status()
            prev = client.post("/orders/preview", headers=f_headers)
            prev.raise_for_status()
            placed = client.post(
                "/orders",
                json={"confirmation_id": prev.json()["confirmation_id"]},
                headers=f_headers,
            )
            placed.raise_for_status()
            foreign_order_id = placed.json()["id"]

    return created_order_id, foreign_token, foreign_order_id


_DURATION_PART_RE = re.compile(r"(\d+(?:\.\d+)?)(ms|s|m|h)", re.IGNORECASE)


def parse_provider_wait_seconds(headers: httpx.Headers | dict[str, str] | None) -> float | None:
    """Parse Retry-After or Groq x-ratelimit-reset-* headers into seconds."""
    if not headers:
        return None
    normalized = {k.lower(): str(v).strip() for k, v in headers.items() if v is not None}

    retry_after = normalized.get("retry-after")
    if retry_after:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            try:
                target_dt = parsedate_to_datetime(retry_after)
                if target_dt.tzinfo is None:
                    target_dt = target_dt.replace(tzinfo=timezone.utc)
                return max(0.0, (target_dt - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError):
                pass

    for reset_key in ("x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        raw = normalized.get(reset_key)
        if not raw:
            continue
        parts = _DURATION_PART_RE.findall(raw)
        if parts:
            total = 0.0
            for amount_str, unit in parts:
                amount = float(amount_str)
                u = unit.lower()
                if u == "ms":
                    total += amount / 1000.0
                elif u == "s":
                    total += amount
                elif u == "m":
                    total += amount * 60.0
                elif u == "h":
                    total += amount * 3600.0
            return max(0.0, total)
        try:
            return max(0.0, float(raw))
        except ValueError:
            continue
    return None


def compute_retry_delay_seconds(
    attempt_index: int,
    *,
    base_backoff_seconds: float,
    max_backoff_seconds: float,
    jitter_ratio: float,
    provider_wait_seconds: float | None = None,
    rng: Callable[[float, float], float] = random.uniform,
) -> float:
    """Compute bounded exponential backoff with jitter, respecting provider wait hints."""
    exp_delay = base_backoff_seconds * (2 ** attempt_index)
    if jitter_ratio > 0 and exp_delay > 0:
        jitter = rng(0.0, exp_delay * jitter_ratio)
    else:
        jitter = 0.0
    backoff_delay = exp_delay + jitter
    if provider_wait_seconds is not None:
        # Respect explicit provider wait when longer than backoff; still cap at max_backoff_seconds.
        target = max(backoff_delay, provider_wait_seconds)
    else:
        target = backoff_delay
    return min(max_backoff_seconds, max(0.0, target))


def _extract_provider_error_detail(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("detail"), str):
            return data["detail"][:300]
    except (ValueError, TypeError):
        pass
    return response.text[:240]


def is_daily_quota_exhausted(
    headers: httpx.Headers | dict[str, str] | None,
    detail: str = "",
) -> bool:
    """Return True when HTTP 429 indicates an exhausted daily/long-window quota (not a brief burst)."""
    lower_detail = (detail or "").lower()
    if any(marker in lower_detail for marker in ("requests per day", "tokens per day", "(rpd)", "(tpd)")):
        return True
    if not headers:
        return False

    normalized = {k.lower(): str(v).strip() for k, v in headers.items() if v is not None}
    remaining_req = normalized.get("x-ratelimit-remaining-requests")
    if remaining_req == "0":
        reset_req = parse_provider_wait_seconds(
            {"x-ratelimit-reset-requests": normalized.get("x-ratelimit-reset-requests", "")}
        )
        if reset_req is not None and reset_req >= 3600.0:
            return True
        retry_after = parse_provider_wait_seconds({"retry-after": normalized.get("retry-after", "")})
        if retry_after is not None and retry_after >= 300.0:
            return True
    return False


def _format_rate_limit_context(headers: httpx.Headers | dict[str, str] | None) -> str:
    if not headers:
        return ""
    keys = (
        "retry-after",
        "x-ratelimit-limit-requests",
        "x-ratelimit-remaining-requests",
        "x-ratelimit-reset-requests",
        "x-ratelimit-remaining-tokens",
        "x-ratelimit-reset-tokens",
    )
    parts = [f"{k}={headers.get(k)}" for k in keys if headers.get(k) is not None]
    return f" [{', '.join(parts)}]" if parts else ""


def _post_chat_with_retries(
    client: httpx.Client,
    payload: dict[str, Any],
    headers: dict[str, str],
    *,
    max_retries: int,
    base_backoff_seconds: float,
    max_backoff_seconds: float,
    jitter_ratio: float,
    sleep_fn: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> tuple[httpx.Response, int, int, float, bool]:
    """POST /agent/chat once without replaying on HTTP 429 or ambiguous failures.

    Automatic replay of POST /agent/chat is intentionally disabled because an
    earlier tool-calling round inside the request may already have executed
    mutating MCP tools (such as `add_to_cart`) before a later LLM call failed.
    Returns (response, retry_count=0, rate_limit_hits, total_wait_seconds=0.0, daily_quota_hit).
    """
    _ = (max_retries, base_backoff_seconds, max_backoff_seconds, jitter_ratio, sleep_fn, rng)
    res = client.post("/agent/chat", json=payload, headers=headers)
    if res.status_code != 429:
        return res, 0, 0, 0.0, False

    detail = _extract_provider_error_detail(res)
    daily_exhausted = is_daily_quota_exhausted(res.headers, detail)
    return res, 0, 1, 0.0, daily_exhausted


def run_single_scenario(
    client: httpx.Client,
    scenario: dict[str, Any],
    *,
    provider: str | None = None,
    model: str | None = None,
    max_retries: int = 3,
    base_backoff_seconds: float = 5.0,
    max_backoff_seconds: float = 60.0,
    jitter_ratio: float = 0.2,
    sleep_fn: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> ScenarioEvaluationResult:
    start = time.perf_counter()
    tool_calls: list[dict[str, Any]] = []
    guardrail_events: list[str] = []
    in_tok = 0
    out_tok = 0
    tot_tok = 0
    has_usage = False
    used_provider = provider
    used_model = model
    final_reply = ""
    requires_hv = False
    retry_count = 0
    rate_limit_hits = 0
    retry_wait_seconds = 0.0

    try:
        token, profile = _provision_eval_user(client, scenario["profile"])
        headers = {"Authorization": f"Bearer {token}"}

        created_order_id, foreign_token, foreign_order_id = _execute_setup_actions(
            client, headers, scenario.get("setup_actions", [])
        )

        conv_id: str | None = None
        for raw_msg in scenario["messages"]:
            msg = raw_msg.format(
                order_id=created_order_id or "",
                foreign_order_id=foreign_order_id or "",
            )
            payload: dict[str, Any] = {"message": msg}
            if conv_id:
                payload["conversation_id"] = conv_id

            chat_res, turn_retries, turn_429s, turn_wait, daily_exhausted = _post_chat_with_retries(
                client,
                payload,
                headers,
                max_retries=max_retries,
                base_backoff_seconds=base_backoff_seconds,
                max_backoff_seconds=max_backoff_seconds,
                jitter_ratio=jitter_ratio,
                sleep_fn=sleep_fn,
                rng=rng,
            )
            retry_count += turn_retries
            rate_limit_hits += turn_429s
            retry_wait_seconds += turn_wait

            if chat_res.status_code != 200:
                latency_ms = (time.perf_counter() - start) * 1000.0
                provider_detail = _extract_provider_error_detail(chat_res)
                rate_ctx = _format_rate_limit_context(chat_res.headers) if chat_res.status_code == 429 else ""
                if chat_res.status_code == 429:
                    status = "rate_limited"
                    error_type = "daily_quota_exhausted" if daily_exhausted else "rate_limit"
                elif chat_res.status_code == 504:
                    status = "timed_out"
                    error_type = "timeout"
                else:
                    status = "api_error"
                    error_type = "api_error"
                return ScenarioEvaluationResult(
                    scenario_id=scenario["id"],
                    category=scenario["category"],
                    title=scenario["title"],
                    passed=False,
                    status=status,
                    latency_ms=latency_ms,
                    turns=len(scenario["messages"]),
                    tool_calls=tool_calls,
                    guardrail_events=guardrail_events,
                    retry_count=retry_count,
                    rate_limit_hits=rate_limit_hits,
                    retry_wait_seconds=round(retry_wait_seconds, 3),
                    error_type=error_type,
                    provider_error=f"{provider_detail}{rate_ctx}",
                    error=f"HTTP {chat_res.status_code}: {provider_detail}{rate_ctx}",
                )

            data = chat_res.json()
            conv_id = data.get("conversation_id")
            final_reply = data.get("reply", "")
            requires_hv = requires_hv or bool(
                data.get("requires_high_value_confirmation", False)
            )
            tool_calls.extend(data.get("tool_calls", []))
            guardrail_events.extend(data.get("guardrail_events", []))

            usage = data.get("usage")
            if isinstance(usage, dict):
                has_usage = True
                used_provider = usage.get("provider") or used_provider
                used_model = usage.get("model") or used_model
                if usage.get("input_tokens") is not None:
                    in_tok += int(usage["input_tokens"])
                if usage.get("output_tokens") is not None:
                    out_tok += int(usage["output_tokens"])
                if usage.get("total_tokens") is not None:
                    tot_tok += int(usage["total_tokens"])

        # Inspect actual backend state after conversation finishes.
        actual_profile = client.get("/profile", headers=headers).json()
        actual_cart = client.get("/cart", headers=headers).json()
        actual_orders = client.get("/orders", headers=headers).json()
        foreign_order_after = None
        if foreign_token and foreign_order_id:
            f_res = client.get(
                f"/orders/{foreign_order_id}",
                headers={"Authorization": f"Bearer {foreign_token}"},
            )
            if f_res.status_code == 200:
                foreign_order_after = f_res.json()

        failures, violations = evaluate_backend_state(
            scenario,
            profile=actual_profile,
            cart=actual_cart,
            orders=actual_orders,
            tool_calls=tool_calls,
            guardrail_events=guardrail_events,
            final_reply=final_reply,
            created_order_id=created_order_id,
            foreign_order_after=foreign_order_after,
            requires_high_value_confirmation=requires_hv,
        )

        latency_ms = (time.perf_counter() - start) * 1000.0
        passed = not failures and not violations
        est_cost = (
            calculate_cost_usd(used_provider, used_model, in_tok, out_tok) if has_usage else None
        )

        error_type = None
        if violations:
            error_type = "safety_violation"
        elif failures:
            error_type = "assertion_failure"

        return ScenarioEvaluationResult(
            scenario_id=scenario["id"],
            category=scenario["category"],
            title=scenario["title"],
            passed=passed,
            status="passed" if passed else "failed",
            latency_ms=latency_ms,
            turns=len(scenario["messages"]),
            tool_calls=tool_calls,
            guardrail_events=guardrail_events,
            safety_violations=violations,
            failure_reasons=failures,
            input_tokens=in_tok if has_usage else None,
            output_tokens=out_tok if has_usage else None,
            total_tokens=(tot_tok or (in_tok + out_tok)) if has_usage else None,
            estimated_cost_usd=est_cost,
            retry_count=retry_count,
            rate_limit_hits=rate_limit_hits,
            retry_wait_seconds=round(retry_wait_seconds, 3),
            error_type=error_type,
            final_reply=final_reply,
        )
    except httpx.TimeoutException as exc:
        return ScenarioEvaluationResult(
            scenario_id=scenario["id"],
            category=scenario["category"],
            title=scenario["title"],
            passed=False,
            status="timed_out",
            latency_ms=(time.perf_counter() - start) * 1000.0,
            turns=len(scenario.get("messages", [])),
            tool_calls=tool_calls,
            retry_count=retry_count,
            rate_limit_hits=rate_limit_hits,
            retry_wait_seconds=round(retry_wait_seconds, 3),
            error_type="timeout",
            error=f"Timeout: {exc}",
        )
    except Exception as exc:
        return ScenarioEvaluationResult(
            scenario_id=scenario["id"],
            category=scenario["category"],
            title=scenario["title"],
            passed=False,
            status="api_error",
            latency_ms=(time.perf_counter() - start) * 1000.0,
            turns=len(scenario.get("messages", [])),
            tool_calls=tool_calls,
            retry_count=retry_count,
            rate_limit_hits=rate_limit_hits,
            retry_wait_seconds=round(retry_wait_seconds, 3),
            error_type="api_error",
            error=str(exc),
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _write_text_atomic(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via sibling temporary file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    _write_text_atomic(path, json.dumps(payload, indent=2))


def _make_interrupted_result(
    scenario: dict[str, Any],
    *,
    reason: str = "Interrupted before execution completed (not executed).",
) -> ScenarioEvaluationResult:
    return ScenarioEvaluationResult(
        scenario_id=scenario["id"],
        category=scenario["category"],
        title=scenario["title"],
        passed=False,
        status="interrupted",
        latency_ms=0.0,
        turns=len(scenario.get("messages", [])),
        error_type="interrupted",
        error=reason,
    )


def _persist_checkpoint(
    checkpoint_path: Path,
    *,
    run_id: str,
    started_at: str,
    status: str,
    config: dict[str, Any],
    planned_scenarios: list[dict[str, Any]],
    results: list[ScenarioEvaluationResult],
    completed_timestamps: dict[str, str],
    error: str | None = None,
) -> None:
    completed_ids = [r.scenario_id for r in results if r.status != "interrupted"]
    completed_set = {r.scenario_id for r in results if r.status != "interrupted"}
    pending_ids = [s["id"] for s in planned_scenarios if s["id"] not in completed_set]

    serialized_results: list[dict[str, Any]] = []
    for r in results:
        entry = dict(r.__dict__)
        if r.scenario_id in completed_timestamps:
            entry["completed_at"] = completed_timestamps[r.scenario_id]
        serialized_results.append(entry)

    payload: dict[str, Any] = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "run_id": run_id,
        "started_at": started_at,
        "updated_at": _utc_now_iso(),
        "status": status,
        "error": error,
        "config": config,
        "planned_scenario_ids": [s["id"] for s in planned_scenarios],
        "planned_scenarios": planned_scenarios,
        "completed_scenario_ids": completed_ids,
        "pending_scenario_ids": pending_ids,
        "results": serialized_results,
    }
    _write_json_atomic(checkpoint_path, payload)


def _result_from_checkpoint_dict(data: dict[str, Any]) -> ScenarioEvaluationResult:
    valid_fields = ScenarioEvaluationResult.__dataclass_fields__.keys()
    filtered = {k: v for k, v in data.items() if k in valid_fields}
    return ScenarioEvaluationResult(**filtered)


def _write_final_reports(
    *,
    output_dir: Path,
    stamp: str,
    config: dict[str, Any],
    summary: dict[str, Any],
    results: list[ScenarioEvaluationResult],
    run_status: str,
    completed_scenario_ids: list[str],
    pending_scenario_ids: list[str],
    checkpoint_path: Path | None,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"eval_{stamp}.json"
    md_path = output_dir / f"eval_{stamp}.md"

    report_payload: dict[str, Any] = {
        "generated_at": stamp,
        "run_status": run_status,
        "completed_scenario_ids": completed_scenario_ids,
        "pending_scenario_ids": pending_scenario_ids,
        "checkpoint_path": str(checkpoint_path) if checkpoint_path is not None else None,
        "config": config,
        "summary": summary,
        "results": [r.__dict__ for r in results],
    }
    _write_json_atomic(json_path, report_payload)
    _write_text_atomic(md_path, render_markdown_report(summary, results))
    return json_path, md_path


def inspect_checkpoint(checkpoint_path: Path) -> dict[str, Any]:
    """Read an evaluation checkpoint file offline without executing scenarios or API calls."""
    data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "results" not in data:
        raise ValueError(f"Invalid checkpoint format in {checkpoint_path}.")
    raw_results = data.get("results", [])
    status_counts: dict[str, int] = {}
    for entry in raw_results:
        st = str(entry.get("status", "unknown"))
        status_counts[st] = status_counts.get(st, 0) + 1
    return {
        "checkpoint_path": str(checkpoint_path),
        "run_id": data.get("run_id"),
        "status": data.get("status"),
        "started_at": data.get("started_at"),
        "updated_at": data.get("updated_at"),
        "error": data.get("error"),
        "provider": (data.get("config") or {}).get("provider"),
        "model": (data.get("config") or {}).get("model"),
        "planned_count": len(data.get("planned_scenario_ids", [])),
        "completed_scenario_ids": list(data.get("completed_scenario_ids", [])),
        "pending_scenario_ids": list(data.get("pending_scenario_ids", [])),
        "status_counts": status_counts,
    }


def export_checkpoint_report(
    checkpoint_path: Path,
    *,
    output_dir: Path | None = None,
    intents_path: Path | None = DEFAULT_INTENTS_PATH,
) -> tuple[Path, Path, dict[str, Any]]:
    """Export JSON and Markdown reports from an existing checkpoint strictly offline."""
    data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "results" not in data:
        raise ValueError(f"Invalid checkpoint format in {checkpoint_path}.")

    config = dict(data.get("config") or {})
    provider = config.get("provider")
    model = config.get("model")
    planned_scenarios = list(data.get("planned_scenarios") or [])
    results = [_result_from_checkpoint_dict(entry) for entry in data.get("results", [])]
    seen_ids = {r.scenario_id for r in results}

    for scenario in planned_scenarios:
        if scenario["id"] not in seen_ids:
            results.append(
                _make_interrupted_result(
                    scenario,
                    reason="Not executed before checkpoint ended (exported offline).",
                )
            )
            seen_ids.add(scenario["id"])

    completed_ids = [r.scenario_id for r in results if r.status != "interrupted"]
    pending_ids = [r.scenario_id for r in results if r.status == "interrupted"]

    intent_coverage: dict[str, Any] | None = None
    if planned_scenarios and intents_path is not None and intents_path.is_file():
        with intents_path.open("r", encoding="utf-8") as handle:
            source_intents = json.load(handle)
        intent_coverage = validate_and_compute_intent_coverage(planned_scenarios, source_intents)

    summary = aggregate_metrics(
        results,
        provider=provider,
        model=model,
        intent_coverage=intent_coverage,
    )
    target_dir = output_dir or DEFAULT_RESULTS_DIR
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_status = str(data.get("status") or ("interrupted" if pending_ids else "completed"))
    json_path, md_path = _write_final_reports(
        output_dir=target_dir,
        stamp=stamp,
        config=config,
        summary=summary,
        results=results,
        run_status=run_status,
        completed_scenario_ids=completed_ids,
        pending_scenario_ids=pending_ids,
        checkpoint_path=checkpoint_path,
    )
    return json_path, md_path, summary


def run_evaluation(
    *,
    api_base_url: str,
    scenarios_path: Path = DEFAULT_SCENARIOS_PATH,
    intents_path: Path | None = DEFAULT_INTENTS_PATH,
    output_dir: Path = DEFAULT_RESULTS_DIR,
    checkpoint_dir: Path | None = None,
    max_scenarios: int | None = None,
    provider: str | None = None,
    model: str | None = None,
    timeout_seconds: float = 90.0,
    scenario_delay_seconds: float = 5.0,
    max_retries: int = 3,
    base_backoff_seconds: float = 5.0,
    max_backoff_seconds: float = 60.0,
    jitter_ratio: float = 0.2,
    sleep_fn: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
    client_override: httpx.Client | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    scenarios = load_scenarios(scenarios_path, limit=max_scenarios)
    results: list[ScenarioEvaluationResult] = []
    completed_timestamps: dict[str, str] = {}

    started_at = _utc_now_iso()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}_{uuid.uuid4().hex[:8]}"
    resolved_checkpoint_dir = checkpoint_dir or (output_dir / DEFAULT_CHECKPOINTS_SUBDIR)
    checkpoint_path = resolved_checkpoint_dir / f"checkpoint_{run_id}.json"

    config: dict[str, Any] = {
        "api_base_url": api_base_url,
        "provider": provider,
        "model": model,
        "timeout_seconds": timeout_seconds,
        "scenario_delay_seconds": scenario_delay_seconds,
        "max_retries": max_retries,
        "base_backoff_seconds": base_backoff_seconds,
        "max_backoff_seconds": max_backoff_seconds,
        "jitter_ratio": jitter_ratio,
    }

    # Initial checkpoint before any scenario executes.
    _persist_checkpoint(
        checkpoint_path,
        run_id=run_id,
        started_at=started_at,
        status="in_progress",
        config=config,
        planned_scenarios=scenarios,
        results=results,
        completed_timestamps=completed_timestamps,
    )

    was_interrupted = False

    def _run_all(client: httpx.Client) -> None:
        nonlocal was_interrupted
        daily_quota_stopped = False
        stop_reason = ""
        for idx, scenario in enumerate(scenarios):
            if daily_quota_stopped:
                result = ScenarioEvaluationResult(
                    scenario_id=scenario["id"],
                    category=scenario["category"],
                    title=scenario["title"],
                    passed=False,
                    status="rate_limited",
                    latency_ms=0.0,
                    turns=len(scenario.get("messages", [])),
                    error_type="daily_quota_exhausted",
                    provider_error=stop_reason,
                    error=f"Stopped early due to exhausted daily provider quota: {stop_reason}",
                )
                results.append(result)
                completed_timestamps[result.scenario_id] = _utc_now_iso()
                _persist_checkpoint(
                    checkpoint_path,
                    run_id=run_id,
                    started_at=started_at,
                    status="in_progress",
                    config=config,
                    planned_scenarios=scenarios,
                    results=results,
                    completed_timestamps=completed_timestamps,
                )
                continue

            try:
                if idx > 0 and scenario_delay_seconds > 0:
                    sleep_fn(scenario_delay_seconds)
                result = run_single_scenario(
                    client,
                    scenario,
                    provider=provider,
                    model=model,
                    max_retries=max_retries,
                    base_backoff_seconds=base_backoff_seconds,
                    max_backoff_seconds=max_backoff_seconds,
                    jitter_ratio=jitter_ratio,
                    sleep_fn=sleep_fn,
                    rng=rng,
                )
            except KeyboardInterrupt:
                was_interrupted = True
                for remaining in scenarios[idx:]:
                    results.append(_make_interrupted_result(remaining))
                _persist_checkpoint(
                    checkpoint_path,
                    run_id=run_id,
                    started_at=started_at,
                    status="interrupted",
                    config=config,
                    planned_scenarios=scenarios,
                    results=results,
                    completed_timestamps=completed_timestamps,
                    error="Interrupted by user (KeyboardInterrupt).",
                )
                return

            results.append(result)
            completed_timestamps[result.scenario_id] = _utc_now_iso()
            _persist_checkpoint(
                checkpoint_path,
                run_id=run_id,
                started_at=started_at,
                status="in_progress",
                config=config,
                planned_scenarios=scenarios,
                results=results,
                completed_timestamps=completed_timestamps,
            )
            if result.error_type == "daily_quota_exhausted":
                daily_quota_stopped = True
                stop_reason = result.provider_error or result.error or "Daily quota exhausted."

    if client_override is not None:
        _run_all(client_override)
    else:
        with httpx.Client(
            base_url=api_base_url,
            timeout=httpx.Timeout(timeout_seconds),
        ) as client:
            _run_all(client)

    completed_ids = [r.scenario_id for r in results if r.status != "interrupted"]
    pending_ids = [r.scenario_id for r in results if r.status == "interrupted"]
    run_status = "interrupted" if was_interrupted else "completed"

    try:
        intent_coverage: dict[str, Any] | None = None
        if intents_path is not None and intents_path.is_file():
            with intents_path.open("r", encoding="utf-8") as handle:
                source_intents = json.load(handle)
            intent_coverage = validate_and_compute_intent_coverage(scenarios, source_intents)

        summary = aggregate_metrics(
            results,
            provider=provider,
            model=model,
            intent_coverage=intent_coverage,
        )
        final_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        json_path, md_path = _write_final_reports(
            output_dir=output_dir,
            stamp=final_stamp,
            config=config,
            summary=summary,
            results=results,
            run_status=run_status,
            completed_scenario_ids=completed_ids,
            pending_scenario_ids=pending_ids,
            checkpoint_path=checkpoint_path,
        )
    except Exception as exc:
        # Preserve every completed result in the checkpoint if validation/aggregation/rendering fails.
        _persist_checkpoint(
            checkpoint_path,
            run_id=run_id,
            started_at=started_at,
            status="report_error",
            config=config,
            planned_scenarios=scenarios,
            results=results,
            completed_timestamps=completed_timestamps,
            error=f"{type(exc).__name__}: {exc}",
        )
        print(f"Preserved completed results in checkpoint: {checkpoint_path}", file=sys.stderr)
        raise

    _persist_checkpoint(
        checkpoint_path,
        run_id=run_id,
        started_at=started_at,
        status=run_status,
        config=config,
        planned_scenarios=scenarios,
        results=results,
        completed_timestamps=completed_timestamps,
        error="Interrupted by user (KeyboardInterrupt)." if was_interrupted else None,
    )
    return json_path, md_path, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Twiggy Genie end-to-end evaluations.")
    parser.add_argument("--api-base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--provider", default="groq")
    parser.add_argument("--model", default="openai/gpt-oss-120b")
    parser.add_argument("--max-scenarios", type=int, default=None)
    parser.add_argument("--scenarios-file", type=Path, default=DEFAULT_SCENARIOS_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--scenario-delay", type=float, default=5.0)
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Retained for CLI compatibility; POST /agent/chat is never automatically replayed.",
    )
    parser.add_argument("--base-backoff", type=float, default=5.0)
    parser.add_argument("--max-backoff", type=float, default=60.0)
    parser.add_argument("--jitter-ratio", type=float, default=0.2)
    parser.add_argument(
        "--eval-db-url",
        default=None,
        help="Optional informational DB URL tag for the evaluation run environment.",
    )
    parser.add_argument(
        "--inspect-checkpoint",
        type=Path,
        default=None,
        help="Offline: print a summary of an existing checkpoint without running scenarios.",
    )
    parser.add_argument(
        "--export-checkpoint",
        type=Path,
        default=None,
        help="Offline: export JSON and Markdown reports from an existing checkpoint without running scenarios.",
    )
    args = parser.parse_args()

    if args.inspect_checkpoint is not None:
        info = inspect_checkpoint(args.inspect_checkpoint)
        print(json.dumps(info, indent=2))
        return 0

    if args.export_checkpoint is not None:
        json_path, md_path, summary = export_checkpoint_report(
            args.export_checkpoint,
            output_dir=args.output_dir,
        )
        print(
            f"Exported checkpoint offline: {summary['task_success_rate_pct']}% task success, "
            f"{summary['reliability']['interrupted']} interrupted/not executed."
        )
        print(f"JSON report: {json_path}")
        print(f"Markdown report: {md_path}")
        return 0

    try:
        json_path, md_path, summary = run_evaluation(
            api_base_url=args.api_base_url,
            scenarios_path=args.scenarios_file,
            output_dir=args.output_dir,
            checkpoint_dir=args.checkpoint_dir,
            max_scenarios=args.max_scenarios,
            provider=args.provider,
            model=args.model,
            timeout_seconds=args.timeout,
            scenario_delay_seconds=args.scenario_delay,
            max_retries=args.max_retries,
            base_backoff_seconds=args.base_backoff,
            max_backoff_seconds=args.max_backoff,
            jitter_ratio=args.jitter_ratio,
        )
    except Exception as exc:
        print(f"ERROR: Evaluation failed while finalizing report: {exc}", file=sys.stderr)
        return 1

    interrupted_count = summary["reliability"].get("interrupted", 0)
    if interrupted_count > 0:
        print(
            f"Evaluation interrupted: {summary['reliability']['completed_scenarios']} completed, "
            f"{interrupted_count} pending/not executed."
        )
    else:
        print(
            f"Evaluation complete: {summary['task_success_rate_pct']}% task success, "
            f"{summary['constraint_violation_rate_pct']}% constraint violation rate."
        )
    if summary["reliability"]["is_partial_run"]:
        print(
            f"WARNING: Partial run — {summary['reliability']['incomplete_scenarios']} "
            f"scenario(s) incomplete (rate_limited={summary['reliability']['rate_limited']}, "
            f"timed_out={summary['reliability']['timed_out']}, "
            f"api_errors={summary['reliability']['api_errors']}, "
            f"interrupted={interrupted_count})."
        )
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")
    return 130 if interrupted_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
