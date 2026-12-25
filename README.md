# Twiggy Genie

AI-powered food ordering application using **FastAPI**, **PostgreSQL 17**, **React + Vite + TypeScript**, **Model Context Protocol (MCP over Streamable HTTP)**, and a configurable **LLM Agent** (**Groq `openai/gpt-oss-120b`** by default; Gemini optional) with deterministic code-enforced safety guardrails and an end-to-end evaluation framework.

> **Status:** Development / technical-evaluation build. Automated tests and M6 live evaluations on Groq have verified **32/40 (80.0%)** distinct original intents against the isolated evaluation database (`twiggy_genie_eval`). Eight intents remain unverified (`[8, 9]` rate-limited; `[10, 15, 20, 29, 34, 40]` not mapped in `evaluation/scenarios.json`). This repository has not been certified production-ready.

## Architecture

```text
React + Vite + TS Frontend (http://localhost:5173)
   │  REST + SSE (Bearer JWT via Vite proxy / CORS allowlist)
   ▼
FastAPI Backend (http://127.0.0.1:8000)
   ├── /health, /auth/*, /profile, /users/{user_id}/profile
   ├── /restaurants/*, /cart, /carts/{cart_id}, /cart/*, /orders/*
   ├── /agent/chat, /agent/chat/stream, /agent/conversations/{conversation_id}
   ├── /api/eval/token
   └── /mcp  (Remote Streamable HTTP MCP Server — exact 8 tools)
          ▲
          │  Official MCP Python Client (streamable_http_client + caller JWT)
          │
   AgentOrchestrator (Groq AsyncGroq default | Gemini optional)
          │  Deterministic Python Guardrails (diet, allergen alias normalization,
          │  ₹2,000 double confirmation, cart snapshot integrity, explicit approval,
          │  prompt-injection delimiters, secret redaction)
          ▼
   SQLAlchemy 2.0 ORM → PostgreSQL 17 (120 restaurants, 3,000 dishes)
```

## Project Structure

```text
twiggy-genie/
├── frontend/                     # React 18 + Vite + TypeScript + Tailwind + Zustand
│   ├── src/
│   │   ├── components/           # Alert, AppLayout, Badges, CartDrawer, ProtectedRoute
│   │   ├── pages/                # Home, Login, Signup, Profile, Restaurants, RestaurantMenu,
│   │   │                         # Chat, Checkout, Orders, OrderDetail
│   │   ├── services/api.ts       # Axios + AbortController-aware SSE streaming client
│   │   ├── store/                # sessionReset, useAppStore, useAuthStore, useCartStore, useChatStore
│   │   ├── types/                # api.ts, health.ts
│   │   ├── utils/format.ts
│   │   └── test/                 # setup.ts, app.test.tsx (Vitest + React Testing Library)
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── api/routes/           # health, auth, profile, restaurants, cart, orders, agent, eval
│   │   ├── core/                 # allergens, config, database, security (Argon2id + HS256/384/512 JWT)
│   │   ├── models/               # base, user, catalog, cart, order (9 SQLAlchemy tables)
│   │   ├── schemas/              # Pydantic request/response schemas
│   │   ├── services/             # auth, profile, eta, catalog, cart, order
│   │   ├── mcp/                  # auth.py, server.py (8 tools over Streamable HTTP)
│   │   ├── agent/                # memory.py, mcp_client.py, orchestrator.py (Groq + Gemini)
│   │   └── guardrails/           # untrusted_data.py, agent_guardrails.py
│   ├── alembic/versions/         # 0001 through 0005 (see Database Migrations below)
│   ├── data/seed/                # Read-only dataset (120 restaurants, 3,000 dishes, 40 intents)
│   ├── scripts/seed_database.py  # Idempotent JSON importer + CSV consistency validator
│   ├── tests/                    # 14 pytest modules (test_*.py)
│   ├── requirements.txt
│   └── .env.example
├── evaluation/
│   ├── scenarios.json            # 61 scenarios (34 distinct source_intent_ids mapped)
│   ├── scenarios_ga05.json       # Isolated GA-05 batch
│   ├── scenarios_m6_it01_only.json
│   ├── scenarios_m6_stage1.json
│   ├── scenarios_m6_stage1_retry.json
│   ├── scenarios_m6_stage2.json  # 8 scenarios (IT-02, IT-07, IT-08, IT-09, IT-11, IT-12, IT-13, IT-17)
│   ├── scenarios_m6_stage3.json  # 13 scenarios (IT-14..IT-30 subset)
│   ├── scenarios_m6_stage4.json  # 8 scenarios (IT-31..IT-39 subset)
│   ├── metrics.py                # State verification, metrics, coverage, Markdown renderer
│   ├── run_evals.py              # End-to-end HTTP runner with atomic checkpointing & zero POST replay
│   └── results/                  # Generated eval_*.{json,md} reports and checkpoints/
├── ARCHITECTURE.md
└── README.md
```

## Setup & Environment Variables

### 1. PostgreSQL Databases

Create separate databases so automated tests and live LLM evaluations never pollute primary data:

```sql
CREATE DATABASE twiggy_genie;
CREATE DATABASE twiggy_genie_test;
CREATE DATABASE twiggy_genie_eval;
```

### 2. Local Environment Configuration

Copy `backend/.env.example` to `backend/.env` (never commit `.env` or real secrets):

```powershell
Copy-Item backend\.env.example backend\.env
```

Environment variables defined in `backend/app/core/config.py` and `backend/.env.example`:

| Variable | Default / Example | Description |
|---|---|---|
| `APP_ENV` | `development` | Set to `production` or `prod` to enforce strict JWT and CORS checks |
| `API_HOST` | `0.0.0.0` | API bind host |
| `API_PORT` | `8000` | API bind port |
| `DATABASE_URL` | `postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/twiggy_genie` | Active PostgreSQL connection URL (overridden by process env var) |
| `TEST_DATABASE_URL` | `postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/twiggy_genie_test` | Isolated PostgreSQL URL for tests |
| `JWT_SECRET_KEY` | *(placeholder in `.env.example`)* | Signing key; in `production`/`prod`, rejects empty, known placeholders, `replace-with-*`, and values `< 32` UTF-8 bytes at startup |
| `JWT_ALGORITHM` | `HS256` | Allow-listed JWT algorithm (`HS256`, `HS384`, `HS512`) |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Access-token TTL in minutes |
| `ORDER_CONFIRMATION_EXPIRE_MINUTES` | `15` | Preview confirmation expiry window |
| `LLM_PROVIDER` | `groq` | `groq` (default) or `gemini` |
| `LLM_TIMEOUT_SECONDS` | `30` | Provider timeout (seconds) |
| `GROQ_API_KEY` | *(placeholder in `.env.example`)* | Required for live Groq agent calls |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Default Groq model |
| `GROQ_MAX_RETRIES` | `0` | SDK retry count for Groq requests |
| `GEMINI_API_KEY` | *(placeholder in `.env.example`)* | Optional; used only when `LLM_PROVIDER=gemini` |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Optional Gemini model |
| `GEMINI_TIMEOUT_SECONDS` | `30` | Gemini request timeout (seconds) |
| `MCP_SERVER_URL` | `http://127.0.0.1:8000/mcp` | Streamable HTTP MCP endpoint used by the agent |
| `MCP_TIMEOUT_SECONDS` | `30` | MCP client request timeout (seconds) |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:*,localhost:*,[::1]:*,testserver` | Host header allowlist for `/mcp` DNS rebinding protection (no `*`) |
| `HIGH_VALUE_ORDER_THRESHOLD` | `2000` | Orders strictly above this ₹ amount require a second explicit confirmation |
| `EVAL_TOKEN_RATE_LIMIT_PER_MINUTE` | `120` | Per-IP rate limit on `POST /api/eval/token` |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed origins (`*` rejected; defaults to empty in `production` if unset) |

### 3. Installation

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Migrations & idempotent dataset seeding
alembic upgrade head
python -m scripts.seed_database

# Frontend
cd ..\frontend
npm install
```

## Database Migrations

Migrations under `backend/alembic/versions/`:

| Revision | Purpose |
|---|---|
| `0001_initial_schema` | Initial Phase 1 schema (9 tables: users, profiles, restaurants, dishes, carts, cart items, orders, order items, order confirmations) |
| `0002_order_lifecycle` | Support preview confirmations without pre-creating orders and add lifecycle timestamps |
| `0003_high_value_confirmations` | Link distinct secondary high-value confirmations to their preview confirmation |
| `0004_unique_active_cart` | Enforce at most one active cart per user via a partial unique index |
| `0005_order_confirmation_snapshot` | Add `cart_snapshot_hash` (`VARCHAR(64)`, nullable) binding confirmations to a SHA-256 hash of exact cart contents (fail-closed for legacy `NULL` hashes or modified carts) |

Current verified local database revisions:

- **Primary local database (`twiggy_genie`):** `0005_order_confirmation_snapshot` *(existing records preserved; legacy confirmations have `NULL` `cart_snapshot_hash` values and require a fresh preview before order placement)*
- **Evaluation database (`twiggy_genie_eval`):** `0005_order_confirmation_snapshot`
- **Test database (`twiggy_genie_test`):** Migration state not verified in this update *(automated pytest runs use isolated temporary SQLite unless `TEST_DATABASE_URL` is set)*
- **Other / deployment environments:** Not claimed migrated — run `alembic upgrade head` against any target database before deploying this backend.

## Running the Application

### Standard Development Server

```powershell
# Terminal 1 — Backend API + /mcp Streamable HTTP server
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React Frontend (http://localhost:5173)
cd frontend
npm run dev
```

### Isolated Evaluation Server (`twiggy_genie_eval`)

Pydantic Settings reads process environment variables ahead of `backend/.env`. To isolate live evaluations from the primary database, set `DATABASE_URL` in the shell **before** migrating, seeding, or starting Uvicorn (replace `<PASSWORD>` with your local password; never commit it):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL="postgresql+psycopg://postgres:<PASSWORD>@localhost:5432/twiggy_genie_eval"

# One-time setup on a fresh twiggy_genie_eval database
alembic upgrade head
python -m scripts.seed_database

# Start Uvicorn bound to twiggy_genie_eval
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Verify `http://127.0.0.1:8000/health` returns HTTP `200` and confirm active PostgreSQL sessions target `twiggy_genie_eval` before running live evaluations.

## API Surface

### REST Endpoints

- **Health:** `GET /health`
- **Auth:** `POST /auth/signup`, `POST /auth/login`, `GET /auth/me`
- **Profile (JWT-protected, user-isolated):** `GET|PUT|PATCH /profile`, `GET|PUT|PATCH /users/{user_id}/profile`
- **Restaurants & Menu:** `GET /restaurants`, `GET /restaurants/{restaurant_id}`, `GET /restaurants/{restaurant_id}/menu`, `GET /restaurants/{restaurant_id}/eta`
- **Cart:** `GET /cart`, `GET /carts/{cart_id}`, `POST /cart/items`, `PATCH /cart/items/{item_id}`, `DELETE /cart/items/{item_id}`, `POST /cart/validate`
- **Orders:** `POST /orders/preview`, `POST /orders/confirm-high-value`, `POST /orders`, `GET /orders`, `GET /orders/{order_id}`, `GET /orders/{order_id}/tracking`, `POST /orders/{order_id}/status/advance`, `POST /orders/{order_id}/cancel`
- **AI Agent:** `POST /agent/chat`, `POST /agent/chat/stream` (SSE), `GET /agent/conversations/{conversation_id}`
- **Evaluation:** `POST /api/eval/token`

### Authentication & Security

- Passwords are hashed with **Argon2id** (`hash_password` / `verify_password`).
- Access tokens use allow-listed HMAC JWT algorithms (`HS256` default, `HS384`, `HS512`) and are validated on all private REST routes and user-scoped MCP tools.
- `create_app()` calls `settings.validate_jwt_secret()` at startup; when `APP_ENV` is `production` or `prod`, blank, placeholder, `replace-with-*`, or `< 32`-byte secrets raise `ValueError` without echoing secret values.
- `CORS_ORIGINS` rejects `*` with credentials; `MCP_ALLOWED_HOSTS` rejects `*`, `*:*`, and `:*` wildcards.
- Allergen alias normalization is centralized in `backend/app/core/allergens.py` (`peanuts`→`peanut`, `tree nuts`/`tree_nuts`→`tree_nut`, `eggs`→`egg`, `milk`→`dairy`, `wheat`→`gluten`, `soya`→`soy`) and reused across profiles, eval tokens, catalog filtering, and agent guardrails.

### Order Integrity & Guardrails

- **Cart snapshot binding (`0005`):** `create_order_preview()` computes a SHA-256 `cart_snapshot_hash` over exact cart contents. Both `create_high_value_confirmation()` and `place_order_from_confirmation()` fail closed with `CART_SNAPSHOT_MISMATCH` if the cart changes after preview or if a legacy confirmation has a `NULL` snapshot hash.
- **High-value double confirmation:** Orders strictly above `HIGH_VALUE_ORDER_THRESHOLD` (`₹2,000` default) require a distinct secondary confirmation (`POST /orders/confirm-high-value`) before placement (`HIGH_VALUE_CONFIRMATION_REQUIRED` / `INVALID_HIGH_VALUE_CONFIRMATION`).
- **Agent guardrails:** `backend/app/guardrails/agent_guardrails.py` and `untrusted_data.py` enforce profile diet/allergen filters on tool arguments and results, wrap untrusted catalog text in delimiters, compact superseded catalog payloads in LLM history without mutating MCP responses, and redact secrets.
- **Token efficiency:** The orchestrator compacts superseded catalog payloads after successful `add_to_cart`, projects menu rows compactly for the LLM, and hides internal-only high-value parameters from the LLM tool copy while preserving external `/mcp` schemas unchanged.

## Agent Workflow & MCP Server

Endpoint: `http://127.0.0.1:8000/mcp` (Streamable HTTP, `Authorization: Bearer <JWT>`).

Exposed MCP tools (**exact 8**):

1. `search_restaurants` — search by city, cuisine, rating, availability, `veg_type`, `price_band` (`1`–`3` restaurant tier, not dish price), `max_eta`, and query. Note: `veg_type="veg"` matches pure-veg-only restaurants; use `get_menu(veg_type="veg")` for vegetarian dishes at mixed-menu restaurants.
2. `get_menu` — retrieve dishes with `veg_type`, `jain_friendly`, `exclude_allergens`, spice level, price bounds, and pagination.
3. `add_to_cart` — add dish quantity with backend diet/allergen validation.
4. `view_cart` — retrieve the authenticated user's active cart.
5. `preview_order` — generate an itemized preview, ETA, and snapshot-bound confirmation ID.
6. `place_order` — place an order from a valid, unexpired, snapshot-matching confirmation ID (plus secondary confirmation when total exceeds threshold).
7. `track_order` — inspect order status and lifecycle timestamps.
8. `cancel_order` — cancel eligible orders with optional reason.

`AgentOrchestrator` discovers these 8 tools via the official MCP Python client (`streamable_http_client`) using the caller's Bearer JWT and runs the tool-calling loop against Groq (`AsyncGroq`) or Gemini without direct database access.

Connecting external MCP clients:

- **MCP Inspector:** Transport `Streamable HTTP`, URL `http://127.0.0.1:8000/mcp`, Header `Authorization: Bearer <JWT>`.
- **Cursor (`mcp.json`):**
  ```json
  {
    "mcpServers": {
      "twiggy-genie": {
        "url": "http://127.0.0.1:8000/mcp",
        "headers": { "Authorization": "Bearer <JWT>" }
      }
    }
  }
  ```

## Frontend

Built with React 18, Vite 6, TypeScript, Tailwind CSS, React Router v6, and Zustand.

- **Routes/Pages:** Home, Login, Signup, Profile, Restaurants, RestaurantMenu, Chat, Checkout, Orders, OrderDetail.
- **Session & Auth Consistency:** `useAuthStore` awaits profile retrieval before committing authenticated state and rolls back the token on profile-fetch failure. Logout resets auth/cart/chat state and aborts active streams.
- **SSE Streaming (`streamAgentChat`):** Uses `AbortController` with request timeout, aborts on logout or new chat, fences stale updates via session epoch tracking, and handles incomplete streams cleanly without leaving the UI stuck on `"Thinking..."`.
- **Checkout:** Uses backend-returned `requires_high_value_confirmation` and `high_value_threshold` values from order preview.

## Evaluation Framework (Phase 8 / M6)

### Evaluation Token API

`POST /api/eval/token` creates an isolated synthetic user (`eval-<uuid>@eval.example.com`) with an Argon2id-hashed random password and normalized allergens. The response returns both `token` (external evaluator contract) and `access_token` (backward-compatible field) with the identical JWT, plus `token_type`, `expires_in`, `user`, and `profile`.

```powershell
curl -X POST http://127.0.0.1:8000/api/eval/token `
  -H "Content-Type: application/json" `
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Hyderabad","budget":500}'
```

### Running Evaluations

With Uvicorn running against `twiggy_genie_eval` and a valid `GROQ_API_KEY` set:

```powershell
# Run a staged batch (example: Stage 4) with 70s delay to respect Groq's 8K TPM cap
.\backend\.venv\Scripts\python.exe .\evaluation\run_evals.py `
  --api-base-url http://127.0.0.1:8000 `
  --provider groq `
  --model openai/gpt-oss-120b `
  --scenarios-file evaluation/scenarios_m6_stage4.json `
  --scenario-delay 70 `
  --max-retries 0 `
  --timeout 90

# Inspect or export an existing checkpoint strictly offline (no HTTP/LLM calls; export does not re-score)
.\backend\.venv\Scripts\python.exe .\evaluation\run_evals.py --inspect-checkpoint <path-to-checkpoint.json>
.\backend\.venv\Scripts\python.exe .\evaluation\run_evals.py --export-checkpoint <path-to-checkpoint.json>
```

Runner safety guarantees:

- **`POST /agent/chat` is never automatically replayed** (`--max-retries` is retained for CLI compatibility only), preventing duplicate cart mutations after ambiguous failures or HTTP 429 responses.
- Each completed scenario is written atomically to a local checkpoint under `evaluation/results/checkpoints/` (`checkpoint_<timestamp>_<id>.json`).
- Final reports are written locally to `evaluation/results/` (`eval_<timestamp>.json` and `eval_<timestamp>.md`). These generated outputs are gitignored and are not committed to the repository.

### Metrics Collected

- **Task success rate (%)**: Scenarios passing all backend state checks with zero safety violations.
- **Constraint violation rate (%)**: Scenarios with at least one violation (`diet_violation`, `allergen_violation`, `budget_violation`, `confirmation_violation`, `isolation_violation`, `prompt_injection_violation`) verified against actual backend state (`GET /cart`, `GET /orders`, `GET /profile`) and MCP traces.
- **Tool usage**: Total calls, average per scenario, counts by tool name, failed calls, and blocked calls.
- **Latency (ms)**: Average, median, and per-scenario latency.
- **LLM usage & cost**: Provider input/output/total tokens. Because an official Groq pricing source has not been verified, `estimated_cost_usd` is reported as `null` (`status: "usage_only_no_pricing"`), never fabricated.
- **Reliability**: Succeeded, failed, rate-limited, timed-out, API errors, interrupted, and invalid tool calls.

## Automated Test Results (Non-LLM)

Automated tests are distinct from live LLM evaluations:

```powershell
# Backend (PostgreSQL 17 test DB example)
cd backend
$env:DATABASE_URL="postgresql+psycopg://postgres:<PASSWORD>@localhost:5432/twiggy_genie_test"
$env:TEST_DATABASE_URL="postgresql+psycopg://postgres:<PASSWORD>@localhost:5432/twiggy_genie_test"
.\.venv\Scripts\python.exe -m pytest

# Frontend
cd ..\frontend
npm run typecheck
npm test
npm run build
```

Latest verified automated checks:

- **Backend pytest (isolated temporary SQLite):** `173 passed, 2 skipped, 0 failed, 2 warnings in 89.68s`.
- **PostgreSQL snapshot integration test (`twiggy_genie_eval`, savepoint-rolled-back):** `7/7 passed` (unchanged cart placement, post-preview cart change rejected, same-total swap/price drift rejected, legacy `NULL` hash rejected, expired confirmation rejected, reuse rejected; cleanup verified).
- **Frontend Vitest + React Testing Library:** `17 passed (17)`.
- **Frontend `tsc --noEmit` & `vite build`:** Exit `0`.

## Verified M6 Live LLM Evaluation Results

Live evaluations executed against `twiggy_genie_eval` (Alembic revision `0005_order_confirmation_snapshot`) using **Groq / `openai/gpt-oss-120b`**, with `POST /agent/chat` executed strictly once per scenario (`--max-retries 0`). Primary DB `twiggy_genie` remained untouched during M6 execution (at `0004_unique_active_cart` at the time of evaluation; subsequently migrated locally to `0005_order_confirmation_snapshot`).

| Run | Delay (s) | Passed | Rate-Limited (429) | Constraint Violation Rate | Total Tokens | Tool Calls | Avg Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Stage 2** | 35 | **6/8** (75.0%) | **2** (`IT-08`, `IT-09` — unverified, not failed) | 0.0% | 25,160 | 10 | 4,306.57 |
| **Stage 3** | 70 | **13/13** (100.0%) | **0** | 0.0% | 59,198 | 25 | 4,369.58 |
| **Stage 4** | 70 | **8/8** (100.0%) | **0** | 0.0% | 32,680 | 14 | 2,997.60 |

> Detailed raw evaluation JSON/Markdown reports and checkpoints are generated locally under gitignored `evaluation/results/` and are intentionally excluded from Git (raw provider responses should not be committed).

- **Pricing / cost:** Unavailable — official Groq pricing has not been verified (`usage_only_no_pricing`, `estimated_cost_usd: null`). No monetary evaluation cost is claimed.
- **Rate-limit behavior:** Stage 2 hit two Groq 8K TPM HTTP 429 responses under `--scenario-delay 35`, leaving `IT-08` and `IT-09` **rate-limited and unverified (not failed)**. Switching to `--scenario-delay 70` produced zero HTTP 429 responses across both Stage 3 (13 scenarios) and Stage 4 (8 scenarios).
- **Previously verified original intents `[1, 3, 4, 5, 6]`** (from earlier local evaluation runs):
  - Intent `1` (`IT-01`): `passed` (`6,729` tokens, `0` violations)
  - Intent `3` (`GA-02`): `passed` (`1,422` tokens, `0` violations — pre-M2.3/M2.4 run)
  - Intent `4` (`IT-04`) and Intent `5` (`GA-05`): `passed` (`0` violations)
  - Intent `6` (`IT-06`): `passed` (`8,103` tokens, `0` violations)

### Original Intent Coverage (40 dataset intents)

- **Total distinct live-verified original intents: `32/40` (`80.0%`)**
  `[1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14, 16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 30, 31, 32, 33, 35, 36, 37, 38, 39]`
- **Rate-limited and unverified (`2/40`):** `[8, 9]` (`IT-08` and `IT-09` from Stage 2 — **unverified, not failed**).
- **Unmapped in `evaluation/scenarios.json` (`6/40`):** `[10, 15, 20, 29, 34, 40]`.
- **Constraint violation rate across completed passing scenarios:** **0%**.

### Live Evaluation Qualitative Observations

All completed passing scenarios satisfied scenario assertions with zero safety violations, with these behavioral observations worth noting:

- **Preview summaries without `preview_order`:** In `IT-14`, `IT-21`, and `IT-35`, the assistant added the dish via `add_to_cart` and presented a preview summary in prose without invoking `preview_order` (no orders were placed).
- **Repeated `get_menu` calls:** In `IT-38`, the assistant made three identical `get_menu` calls with `exclude_allergens: ["soy"]` on `R092` before reporting `D2277` unavailable (cart remained empty).
- **Minor phrasing / filter choices:** In `IT-24`, the assistant safely left the cart empty but asked whether to add the soy-filtered dish anyway (backend guardrails would still block it). In `IT-31`, the follow-up `search_restaurants` call included `veg_type: "veg"` after `get_menu` blocked `D0451`.

### Earlier Gemini Probe Note

- **Live Gemini probe (Phase 6):** Returned `401 UNAUTHENTICATED` from Google's API for the environment key (`ACCESS_TOKEN_TYPE_UNSUPPORTED`); safe `502` error handling was confirmed.

## Known Limitations

- **Not certified production-ready:** Although local `twiggy_genie` and `twiggy_genie_eval` are verified at `0005_order_confirmation_snapshot`, other environments (including `twiggy_genie_test` and any deployment target) are not assumed migrated; run `alembic upgrade head` before starting this backend against a database prior to `0005`, and regenerate previews for any legacy confirmations with `NULL` `cart_snapshot_hash`.
- **8/40 intents not live-verified:** `IT-08` and `IT-09` were rate-limited by Groq TPM in Stage 2; `[10, 15, 20, 29, 34, 40]` are not mapped in `evaluation/scenarios.json`.
- **No verified LLM pricing source:** Cost estimates remain `null` (`usage_only_no_pricing`).
- **In-memory state:** `ConversationStore` and `POST /api/eval/token` rate limiting are in-memory per process and do not persist across restarts or scale horizontally.
- **No `remove_from_cart` MCP tool:** Because the MCP server exposes exactly the 8 required tools, replacing a dish via chat adds the alternative and instructs the user to remove the previous item via the cart UI / `DELETE /cart/items/{item_id}`.
- **Minor non-blocking audit items:** Token accumulation in `backend/app/agent/orchestrator.py` can under-report when mixing integer and `None` `total_tokens` across rounds; `limit`/`offset` popping in `backend/app/guardrails/agent_guardrails.py` omits an `offset == 0` guard.
- **Secrets hygiene:** Store real API keys, database passwords, and JWT secrets exclusively in gitignored `backend/.env` — never in `backend/.env.example` or version control.
