# Twiggy Genie

AI-powered food ordering application using **FastAPI**, **PostgreSQL 17**, **React + Vite + TypeScript**, **Model Context Protocol (MCP over Streamable HTTP)**, and a configurable **LLM Agent** (**Groq `openai/gpt-oss-120b`** by default; Gemini optional) with deterministic code-enforced safety guardrails and an end-to-end evaluation framework.

## Architecture

```text
React + Vite + TS Frontend (http://localhost:5173)
   │  REST + SSE (Bearer JWT via Vite proxy / same-origin)
   ▼
FastAPI Backend (http://127.0.0.1:8000)
   ├── /health, /auth/*, /profile, /users/{id}/profile
   ├── /restaurants/*, /cart, /carts/*, /orders/*
   ├── /agent/chat, /agent/chat/stream, /agent/conversations/{id}
   ├── /api/eval/token
   └── /mcp  (Remote Streamable HTTP MCP Server — exact 8 tools)
          ▲
          │  Official MCP Python Client (streamable_http_client + caller JWT)
          │
   AgentOrchestrator (Groq AsyncGroq default | Gemini optional)
          │  Deterministic Python Guardrails (diet, allergen, ₹2,000 double confirm,
          │  explicit approval, prompt-injection delimiters, secret redaction)
          ▼
   SQLAlchemy 2.0 ORM → PostgreSQL 17 (120 restaurants, 3,000 dishes)
```

## Project Structure

```text
twiggy-genie/
├── frontend/                     # React + Vite + TypeScript + Tailwind + Zustand
│   ├── src/
│   │   ├── components/           # AppLayout, CartDrawer, ProtectedRoute, Badges, Alert
│   │   ├── pages/                # Login, Signup, Profile, Restaurants, Menu, Chat, Checkout, Orders, OrderDetail
│   │   ├── services/api.ts       # Centralized Axios + SSE streaming client
│   │   ├── store/                # useAuthStore, useCartStore, useChatStore
│   │   ├── types/api.ts
│   │   ├── utils/format.ts
│   │   └── test/app.test.tsx     # Vitest + React Testing Library suite
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── api/routes/           # health, auth, profile, restaurants, cart, orders, agent, eval
│   │   ├── core/                 # config, database, security (Argon2id + HS256 JWT)
│   │   ├── models/               # 9 SQLAlchemy 2.0 tables
│   │   ├── schemas/
│   │   ├── services/             # auth, profile, eta, catalog, cart, order
│   │   ├── mcp/                  # auth.py, server.py (8 tools over Streamable HTTP)
│   │   ├── agent/                # memory.py, mcp_client.py, orchestrator.py (Groq + Gemini)
│   │   └── guardrails/           # untrusted_data.py, agent_guardrails.py
│   ├── alembic/versions/         # 0001_initial_schema, 0002_order_lifecycle
│   ├── data/seed/                # Read-only dataset (120 restaurants, 3,000 dishes, 40 intents)
│   ├── scripts/seed_database.py  # Idempotent JSON importer + CSV consistency validator
│   ├── tests/                    # 77 pytest tests covering Phases 1–8
│   ├── requirements.txt
│   └── .env.example
├── evaluation/
│   ├── scenarios.json            # 29 structured scenarios (multi-turn + adversarial)
│   ├── metrics.py                # State verification, metrics, cost, Markdown renderer
│   ├── run_evals.py              # Configurable end-to-end HTTP evaluation runner
│   └── results/                  # Generated JSON & Markdown evaluation reports
├── ARCHITECTURE.md
└── README.md
```

## Setup & Environment Variables

### 1. PostgreSQL Databases

```sql
CREATE DATABASE twiggy_genie;
CREATE DATABASE twiggy_genie_test;
```

### 2. Local Environment Configuration

Copy `backend/.env.example` to `backend/.env` (never commit `.env`):

```powershell
Copy-Item backend\.env.example backend\.env
```

Key environment variables:

| Variable | Default / Example | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://postgres@localhost:5432/twiggy_genie` | Primary PostgreSQL connection URL |
| `TEST_DATABASE_URL` | `postgresql+psycopg://postgres@localhost:5432/twiggy_genie_test` | Isolated test PostgreSQL URL |
| `JWT_SECRET_KEY` | *(strong random 32+ byte secret)* | HS256 JWT signing key |
| `JWT_ALGORITHM` | `HS256` | Allow-listed JWT algorithm |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Token TTL in minutes |
| `ORDER_CONFIRMATION_EXPIRE_MINUTES` | `15` | Preview confirmation expiry |
| `LLM_PROVIDER` | `groq` | `groq` (default) or `gemini` |
| `GROQ_API_KEY` | *(your Groq API key)* | Required for live Groq agent calls |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Default Groq model |
| `GEMINI_API_KEY` | *(optional)* | Used only when `LLM_PROVIDER=gemini` |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Optional Gemini model |
| `LLM_TIMEOUT_SECONDS` | `30` | Provider request timeout |
| `MCP_SERVER_URL` | `http://127.0.0.1:8000/mcp` | Streamable HTTP MCP endpoint used by the agent |
| `HIGH_VALUE_ORDER_THRESHOLD` | `2000` | Orders above ₹2,000 require two explicit confirmations |
| `EVAL_TOKEN_RATE_LIMIT_PER_MINUTE` | `120` | Per-IP rate limit on `POST /api/eval/token` |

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

## Running the Application

```powershell
# Terminal 1 — Backend API + /mcp Streamable HTTP server
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React Frontend (proxies API calls to localhost:8000)
cd frontend
npm run dev
```

## Connecting MCP Clients

Endpoint: `http://127.0.0.1:8000/mcp` (Streamable HTTP, `Authorization: Bearer <JWT>`).

Exposed tools (exact 8): `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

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

## Evaluation Framework (Phase 8)

### Evaluation Token API

`POST /api/eval/token` creates a brand-new, isolated synthetic user (`eval-<uuid>@eval.example.com`) with an Argon2id-hashed random password and normalized allergens (`peanuts` → `peanut`, `tree nuts` → `tree_nut`, `eggs` → `egg`).

```powershell
curl -X POST http://127.0.0.1:8000/api/eval/token `
  -H "Content-Type: application/json" `
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Hyderabad","budget":500}'
```

### Running Evaluations

Start the backend with a valid `GROQ_API_KEY` in `backend/.env`, then run:

```powershell
backend\.venv\Scripts\python.exe evaluation\run_evals.py `
  --api-base-url http://127.0.0.1:8000 `
  --provider groq `
  --model openai/gpt-oss-120b `
  --max-scenarios 29
```

JSON and Markdown reports are written to `evaluation/results/eval_<timestamp>.{json,md}`.

### Metrics Collected

- **Task success rate (%)**: Percentage of scenarios passing all state checks with zero safety violations.
- **Constraint violation rate (%)**: Percentage of scenarios with at least one violation (`diet_violation`, `allergen_violation`, `budget_violation`, `confirmation_violation`, `isolation_violation`, `prompt_injection_violation`). Safety violations are verified against actual backend state (`GET /cart`, `GET /orders`, `GET /profile`) and MCP traces, never only the LLM reply.
- **Tool usage**: Total calls, average per scenario, counts by tool name, failed calls, and blocked calls.
- **Latency (ms)**: Average, median, and per-scenario wall-clock latency.
- **LLM cost**: Actual provider input/output/total tokens and estimated USD cost using documented pricing; marked `unavailable` (`null`) when usage or pricing is absent (never fabricated as `0`).
- **Reliability**: Succeeded, failed, timed-out, API errors, and invalid tool calls.

## Testing

```powershell
# Backend (77 tests against isolated PostgreSQL 17 test DB)
cd backend
$env:DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/twiggy_genie_test"
$env:TEST_DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/twiggy_genie_test"
.\.venv\Scripts\python.exe -m pytest

# Frontend (typecheck, Vitest, production build)
cd ..\frontend
npm run typecheck
npm test
npm run build
```

## Actual Verified Results

- **Backend Pytest (PostgreSQL 17 `twiggy_genie_test`):** `77 passed, 1 warning in 55.17s` (unit tests with mocked LLMs + integration tests against real `/mcp` Streamable HTTP, `/api/eval/token`, REST APIs, and 16 parameterized adversarial backend-state safety checks).
- **Frontend Vitest + React Testing Library:** `9 passed (9) in 10.56s`.
- **Frontend TypeScript (`tsc --noEmit`) & Production Build (`vite build`):** Exit `0` (verified in Phase 7).
- **Live Groq end-to-end evaluation (`evaluation/run_evals.py`):** **Not executed** because `GROQ_API_KEY` is not yet set in `backend/.env` or the shell environment.
- **Live Gemini probe (Phase 6):** Returned `401 UNAUTHENTICATED` from Google's API for the environment key (`ACCESS_TOKEN_TYPE_UNSUPPORTED`); safe `502` error handling confirmed.

## Known Limitations

- `ConversationStore` is in-memory (single-process; does not persist conversations across server restarts).
- Rate limiting on `POST /api/eval/token` is in-memory per process.
- Because the MCP server exposes exactly the 8 required tools (no `remove_from_cart` MCP tool), replacing a dish via chat adds the alternative and asks the user to remove the old item manually via the cart UI / `DELETE /cart/items/{item_id}`.
- Live Groq evaluation results require a valid `GROQ_API_KEY` in `backend/.env`.
- `backend/.env.example` should only contain placeholder secrets; store real keys exclusively in gitignored `backend/.env`.
