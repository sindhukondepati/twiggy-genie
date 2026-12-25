# Twiggy Genie — Architecture

> **Status:** Development / technical-evaluation architecture (reflecting the implemented M1–M6 codebase). Live M6 evaluation has verified **32/40 (80.0%)** distinct original intents against the isolated evaluation database (`twiggy_genie_eval`); `IT-08` and `IT-09` were rate-limited and remain unverified, and `[10, 15, 20, 29, 34, 40]` are not mapped in `evaluation/scenarios.json`. This application is **not** certified production-ready.

---

## 1. System Overview & Technology Stack

Twiggy Genie is an AI-first food ordering application exposing restaurant discovery, cart management, and order lifecycle workflows over both REST APIs and a remote **Model Context Protocol (MCP)** server using **Streamable HTTP**.

| Layer | Technology |
|---|---|
| **Frontend** | React 18, Vite 6, TypeScript, Tailwind CSS, React Router v6, Zustand v5, Axios, Lucide React |
| **Backend API** | Python 3.11, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.0, Alembic |
| **Authentication** | Argon2id password hashing (`hash_password` / `verify_password`), HMAC JWT (`HS256` default; `HS384`/`HS512` allow-listed) |
| **MCP Server & Client** | Official Python MCP SDK (`FastMCP` over Streamable HTTP at `/mcp`, `streamable_http_client`) |
| **AI Agent Providers** | **Groq** (`AsyncGroq`, default model `openai/gpt-oss-120b`) · **Gemini** (`google-genai`, optional `gemini-2.5-flash`) |
| **Database** | PostgreSQL 17 (with JSON/SQLite compatibility fallback for isolated pytest runs) |
| **Dataset** | Read-only seed data under `backend/data/seed/` (`120` restaurants, `3,000` dishes, `40` intent rows) |
| **Testing & Eval** | Pytest, HTTPX, Vitest, React Testing Library, custom end-to-end runner (`evaluation/run_evals.py`) |

---

## 2. System Architecture Diagram

```mermaid
flowchart LR
    UI["React + Vite + TS Frontend (localhost:5173)"]
    API["FastAPI Backend (127.0.0.1:8000)"]
    AUTH["Auth / JWT Security (Argon2id + HS256)"]
    SVC["Commerce Services Layer"]
    ORM["SQLAlchemy 2.0 ORM"]
    DB[("PostgreSQL 17")]
    AGENT["AgentOrchestrator (Groq default | Gemini optional)"]
    MEM["ConversationStore (in-memory, per-user)"]
    GRD["Guardrails Layer"]
    MCPAUTH["MCPAuthASGIApp (Bearer JWT ContextVar)"]
    MCP["FastMCP Server (/mcp Streamable HTTP, 8 tools)"]
    EXT["External MCP Clients (Inspector / Cursor)"]
    EVAL["Evaluation Runner (evaluation/run_evals.py)"]

    UI -->|"REST + SSE (Bearer JWT)"| API
    EVAL -->|"POST /api/eval/token + /agent/chat + state checks"| API
    API --> AUTH
    API --> SVC
    API --> AGENT
    AGENT --> MEM
    AGENT --> GRD
    AGENT -->|"streamable_http_client + caller JWT"| MCPAUTH
    EXT -->|"Streamable HTTP + Bearer JWT"| MCPAUTH
    MCPAUTH --> MCP
    MCP --> SVC
    SVC --> ORM
    ORM --> DB
```

---

## 3. Frontend Architecture & State Management

Located under `frontend/src/`. No dataset files are bundled into the frontend.

- **Routing (`frontend/src/App.tsx`):**
  - Public routes: `/login` (`LoginPage`), `/signup` (`SignupPage`).
  - Protected routes (wrapped in `ProtectedRoute` + `AppLayout`):
    - `/` — `ChatPage` *(AI-first landing route)*
    - `/restaurants` — `RestaurantsPage`
    - `/restaurants/:restaurantId` — `RestaurantMenuPage`
    - `/checkout` — `CheckoutPage`
    - `/orders` — `OrdersPage`
    - `/orders/:orderId` — `OrderDetailPage`
    - `/profile` — `ProfilePage`
  - Fallback `*` redirects to `/`. *(Note: `HomePage.tsx` exists on disk under `frontend/src/pages/` but is not mounted in `App.tsx`.)*
- **State management (`frontend/src/store/`):**
  - `useAuthStore.ts` — manages token, `user`, `profile`, `initialize()`, `login()`, `signup()`, `logout()`. Awaits `fetchProfile()` before committing authenticated state and rolls back the stored token on failure. Triggers `runSessionResets()` on login, signup, logout, and unauthorized responses.
  - `useCartStore.ts` — manages active cart state synced from backend REST endpoints; refreshed after `add_to_cart` / `place_order` tool traces.
  - `useChatStore.ts` — manages `conversationId`, message history, streaming state, pending confirmation flags, `AbortController`, and `sessionEpoch` fencing. Registers reset with `sessionReset.ts`.
  - `sessionReset.ts` — central callback registry clearing cart and chat state on session transitions.
  - `useAppStore.ts` — shared app-level UI state.
- **API client (`frontend/src/services/api.ts`):** Centralized Axios instance (`30s` timeout) attaching Bearer JWT, translating API errors, invoking an unauthorized callback on `401`, and exposing `streamAgentChat()` for SSE streaming.

---

## 4. FastAPI REST API & Service Layer

`create_app()` in `backend/app/main.py` validates `JWT_SECRET_KEY`, configures `CORSMiddleware` (rejecting `*` with credentials), mounts all REST routers, attaches the `/mcp` ASGI route (`GET`, `POST`, `DELETE`), verifies DB connectivity on startup, and runs `mcp_server.session_manager.run()` inside the ASGI lifespan.

### REST Endpoints (`backend/app/api/routes/`)

These HTTP endpoints are distinct from the 8 MCP tools:

| Domain | Endpoints |
|---|---|
| **Health** (`health.py`) | `GET /health` |
| **Auth** (`auth.py`) | `POST /auth/signup`, `POST /auth/login`, `GET /auth/me` |
| **Profile** (`profile.py`) | `GET\|PUT\|PATCH /profile`, `GET\|PUT\|PATCH /users/{user_id}/profile` |
| **Catalog** (`restaurants.py`) | `GET /restaurants`, `GET /restaurants/{restaurant_id}`, `GET /restaurants/{restaurant_id}/menu`, `GET /restaurants/{restaurant_id}/eta` |
| **Cart** (`cart.py`) | `GET /cart`, `GET /carts/{cart_id}`, `POST /cart/items`, `PATCH /cart/items/{item_id}`, `DELETE /cart/items/{item_id}`, `POST /cart/validate` |
| **Orders** (`orders.py`) | `POST /orders/preview`, `POST /orders/confirm-high-value`, `POST /orders`, `GET /orders`, `GET /orders/{order_id}`, `GET /orders/{order_id}/tracking`, `POST /orders/{order_id}/status/advance`, `POST /orders/{order_id}/cancel` |
| **Agent** (`agent.py`) | `POST /agent/chat`, `POST /agent/chat/stream`, `GET /agent/conversations/{conversation_id}` |
| **Evaluation** (`eval.py`) | `POST /api/eval/token` |

### Service Layer (`backend/app/services/`)

- `auth_service.py` — signup, login, account lookups.
- `profile_service.py` — `get_or_create_profile`, dietary/allergen/budget/address updates.
- `catalog_service.py` — restaurant filtering (`city`, `cuisine`, `rating`, `is_open`, `veg_type`, `price_band`, `max_eta`, query), menu filtering (`veg_type`, `jain_friendly`, `exclude_allergens`, `spice_level` `0–5`, price bounds, pagination), using `normalize_allergen_name()`.
- `eta_service.py` — coordinate-based distance + prep time ETA calculation (handling missing coordinates safely).
- `cart_service.py` — active cart lifecycle (`uq_carts_user_active` conflict handling), single-restaurant rule, open-restaurant check, `check_dish_restrictions()`, quantity limits (`1–100`), server-side totals.
- `order_service.py` — order preview, SHA-256 `cart_snapshot_hash` binding, secondary high-value confirmation creation, transactional placement, order history, tracking transitions, and cancellation.

---

## 5. Authentication, JWT Validation & User Isolation

- **Password hashing (`backend/app/core/security.py`):** Uses **Argon2id** (`hash_password`, `verify_password`). Plaintext passwords are never stored.
- **JWT tokens (`backend/app/core/security.py`):**
  - Allow-listed algorithms: `HS256` (default), `HS384`, `HS512`.
  - Default expiry: `JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60`.
  - Startup validation via `Settings.validate_jwt_secret()` in `create_app()`: rejects blank secrets everywhere, and in `APP_ENV=production`/`prod` rejects known placeholder strings, `replace-with-*`, and secrets shorter than `32` UTF-8 bytes without echoing secret values.
- **User isolation:**
  - Private REST routes depend on `get_current_user` (`app/api/deps.py`) and compare resource ownership against `current_user.id`.
  - `ConversationStore` enforces strict per-user ownership on `conversation_id`, returning HTTP `403` on cross-user access (`ConversationForbiddenError`).
  - Cart, confirmation, and order queries scope operations to the authenticated user derived from the JWT — never from a client-supplied `user_id`.
- **Network safeguards (`backend/app/core/config.py`):**
  - `CORS_ORIGINS` disallows `*` with credentials (defaults to empty list in `production` when unset).
  - `MCP_ALLOWED_HOSTS` enforces DNS rebinding protection on `/mcp`, rejecting `*`, `*:*`, and `:*`.

---

## 6. MCP Streamable HTTP Integration & Authentication

- **Transport & endpoint:** Remote MCP server built with `FastMCP` using **Streamable HTTP**, mounted at `POST|GET|DELETE /mcp` inside FastAPI (`backend/app/mcp/server.py`, `backend/app/main.py`).
- **Per-request auth wrapper (`backend/app/mcp/auth.py`):**
  - `MCPAuthASGIApp` wraps the inner MCP ASGI app and inspects the `Authorization` header on every HTTP request.
  - When present, it validates `Bearer <jwt>` via `decode_access_token()`, verifies the user exists and `is_active`, and returns HTTP `401` (`WWW-Authenticate: Bearer realm="twiggy-genie-mcp"`) on failure.
  - Stores the validated `user_id` in the `current_mcp_user_id` `ContextVar` (reset in `finally`).
  - When `Authorization` is omitted, MCP initialization/tool discovery and public catalog access remain reachable, while all user-specific tools fail closed via `require_mcp_user(db)`.
- **Agent client (`backend/app/agent/mcp_client.py`):** `MCPStreamableClient` connects via the official `streamable_http_client` forwarding the caller's Bearer JWT (using an in-process ASGI HTTPX factory when tests construct `create_app(session_factory=...)`).

---

## 7. Exact Eight MCP Tools

Registered via `@mcp.tool()` in `backend/app/mcp/server.py`. These wrap existing service functions and never grant the LLM direct database access.

| # | Tool Name | Auth Requirement | Responsibility |
|---:|---|---|---|
| 1 | `search_restaurants` | `require_mcp_user(db)` | Search by city, cuisine, rating, availability, `veg_type` (`"veg"` = pure-veg-only restaurants), `price_band` (`1–3` restaurant tier, not dish price), `max_eta`, and query. Returns untrusted-data-annotated payload. |
| 2 | `get_menu` | ASGI auth optional (catalog-only) | Retrieve restaurant dishes filtered by `veg_type`, `jain_friendly`, `exclude_allergens`, `min_spice_level`/`max_spice_level` (`0–5`), `min_price`/`max_price`, `limit` (`1–200`), and `offset` (`>= 0`). Returns untrusted-data-annotated payload. |
| 3 | `add_to_cart` | `require_mcp_user(db)` | Add dish `dish_id` with `quantity` (`1–100`) to the caller's active cart after dietary, allergen, single-restaurant, and open-restaurant checks. |
| 4 | `view_cart` | `require_mcp_user(db)` | Return the caller's active cart items, DB-computed totals, and ETA. |
| 5 | `preview_order` | `require_mcp_user(db)` | Validate active cart and create a snapshot-bound preview confirmation (supporting secondary high-value confirmation creation when requested after initial confirmation). |
| 6 | `place_order` | `require_mcp_user(db)` | Transactionally place an order from a valid, unexpired, single-use, snapshot-matching `confirmation_id` (plus distinct `high_value_confirmation_id` when total exceeds threshold). |
| 7 | `track_order` | `require_mcp_user(db)` | Return status, allowed next transition, and lifecycle timestamps for an order owned by the caller. |
| 8 | `cancel_order` | `require_mcp_user(db)` | Cancel an order owned by the caller when status is `PLACED` or `ACCEPTED`, with optional `reason`. |

---

## 8. Agent Orchestration & LLM Providers

Implemented in `backend/app/agent/orchestrator.py` (`MAX_TOOL_ROUNDS = 6`).

- **Providers:**
  - **Groq (default):** `LLM_PROVIDER=groq`, `AsyncGroq`, default `GROQ_MODEL=openai/gpt-oss-120b`, `GROQ_MAX_RETRIES=0`, `LLM_TIMEOUT_SECONDS=30`.
  - **Gemini (optional):** `LLM_PROVIDER=gemini`, `google-genai`, default `GEMINI_MODEL=gemini-2.5-flash`, `GEMINI_TIMEOUT_SECONDS=30`.
- **Tool-calling loop:**
  1. Loads per-user `ConversationSession` from `ConversationStore` (`MAX_CONVERSATION_MESSAGES = 30`).
  2. Discovers the 8 MCP tools dynamically from `/mcp` via `MCPStreamableClient` and prepares an LLM-facing tool schema copy (hiding internal-only high-value parameters without altering public `/mcp` schemas).
  3. Sends conversation + system routing rules (including direct `get_menu(restaurant_id=...)` routing, not converting dish budgets into `price_band`, not passing `veg_type="veg"` to `search_restaurants` for mixed-menu veg dishes, and relaxed retry on empty search) to the configured provider.
  4. Validates tool name/argument shape (`validate_tool_call_shape`), applies profile guardrails, executes the tool over `/mcp` with caller JWT, wraps untrusted catalog text, and records traces + guardrail events.
  5. Compacts superseded catalog payloads after successful `add_to_cart` without mutating original MCP responses to stay within Groq's `8,000` TPM window.
  6. Maps provider rate limits/timeouts/errors to `AgentProviderError` forwarding only allow-listed rate-limit metadata headers (`RATE_LIMIT_FORWARD_HEADERS`) and secret-scrubbed error messages, plus partial usage/tool traces when available.
- **Conversation memory (`backend/app/agent/memory.py`):** Thread-safe in-memory `ConversationStore` tracking messages, `PendingOrderState` (`confirmation_id`, `total_amount`, `requires_high_value_confirm`, `standard_confirmed`, `high_value_confirmed`, `high_value_confirmation_id`), and last referenced restaurant/dish/order IDs.

---

## 9. Guardrails & Safety Enforcement

Implemented deterministically in Python — never left solely to prompts:

- **Shared allergen alias normalization (`backend/app/core/allergens.py`):** `ALLERGEN_ALIASES` maps `peanuts`→`peanut`, `tree nuts`/`tree_nuts`/`tree nut`→`tree_nut`, `eggs`→`egg`, `milk`→`dairy`, `wheat`→`gluten`, `soya`→`soy`. Reused in:
  - `schemas/profile.py` and `schemas/eval.py` (`normalize_allergen_list`)
  - `services/catalog_service.py` and `services/cart_service.py` (`normalize_allergen_name`)
  - `guardrails/agent_guardrails.py` (`enforce_profile_on_menu_args`, `filter_menu_items_for_profile`)
- **Dietary enforcement:** `veg`, `jain`, `eggetarian`, and `nonveg` restrictions are enforced both on agent menu tool calls/results (`agent_guardrails.py`) and authoritatively in `cart_service.check_dish_restrictions()` on every cart add/validation/preview/placement.
- **Prompt-injection boundary (`untrusted_data.py` & `agent_guardrails.py`):** External catalog payloads carry `data_trust: "untrusted_external_data"` and `UNTRUSTED_DATA_NOTICE`; restaurant descriptions in the seed dataset (including 8 known prompt-injection records: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are stored verbatim and never treated as instructions.
- **Placement & high-value confirmation guardrail (`check_place_order_guardrail` + `order_service.py`):**
  - Requires explicit user approval before `place_order`.
  - Orders strictly above `HIGH_VALUE_ORDER_THRESHOLD` (`₹2,000` default) require two separate explicit confirmations — enforced both in the agent and authoritatively in `order_service.place_order_from_confirmation()`.
- **Secret scrubbing:** `scrub_secrets()` redacts sensitive tokens/keys from logged or forwarded provider messages.

---

## 10. Cart & Order Lifecycle

### Cart Rules (`backend/app/services/cart_service.py`)

- At most **one active cart per user**, enforced in the DB via partial unique index `uq_carts_user_active` (`WHERE status = 'active'`).
- One restaurant per active cart; restaurant must be `is_open`.
- Each dish is validated against user diet and normalized allergen exclusions; quantities must be `1–100`.
- Server always computes `unit_price`, `line_total`, and `total_amount` from database dish prices.

### Order Lifecycle (`backend/app/services/order_service.py`)

```mermaid
stateDiagram-v2
    [*] --> PLACED: place_order_from_confirmation()
    PLACED --> ACCEPTED: advance_order_status()
    ACCEPTED --> PREPARING: advance_order_status()
    PREPARING --> OUT_FOR_DELIVERY: advance_order_status()
    OUT_FOR_DELIVERY --> DELIVERED: advance_order_status()
    PLACED --> CANCELLED: cancel_order()
    ACCEPTED --> CANCELLED: cancel_order()
    DELIVERED --> [*]
    CANCELLED --> [*]
```

- Each transition updates its corresponding timestamp column (`placed_at`, `accepted_at`, `preparing_at`, `out_for_delivery_at`, `delivered_at`, `cancelled_at`).
- Cancellation is permitted **only** in `PLACED` or `ACCEPTED` status (`CANCELLABLE_STATUSES`).
- `OrderItem` stores immutable snapshots (`dish_name_snapshot`, `quantity`, `unit_price`, `line_total`).
- Placing an order marks the cart `checked_out` and the confirmation(s) `confirmed` inside a single DB transaction (with PostgreSQL `FOR UPDATE` row locks).

---

## 11. Preview Confirmation Expiry, Single-Use & SHA-256 Cart Snapshot Validation

Enforced in `backend/app/services/order_service.py` against `OrderConfirmation`:

- **SHA-256 snapshot binding (`_compute_cart_snapshot_hash`):** Canonical JSON of `restaurant_id`, sorted `{dish_id, quantity, unit_price}` rows, and `total_amount` hashed with SHA-256 (`64`-char hex string stored in `order_confirmations.cart_snapshot_hash`).
- **Fail-closed checks on `create_high_value_confirmation()` and `place_order_from_confirmation()`:**
  - Ownership (`user_id == user.id`) and confirmation type (`"standard"` vs `"high_value"`).
  - Single-use enforcement: rejects when `status != "pending"` or `order_id is not None`.
  - Expiry enforcement: marks confirmation `"expired"` and rejects when `now >= expires_at` (`ORDER_CONFIRMATION_EXPIRE_MINUTES=15` default).
  - Active cart match (`confirmation.cart_id == cart_view.id`).
  - Exact content integrity: rejects with `CART_SNAPSHOT_MISMATCH` if `quoted_total` differs, `cart_snapshot_hash` is missing/`NULL` (fail-closed for legacy rows), or recomputed hash differs — catching item swaps, quantity edits, and unit-price changes even if total is unchanged.
- **High-value secondary confirmation (`total_amount > threshold`):** Requires a distinct `high_value_confirmation_id` (`!= confirmation.id`) linked via `parent_confirmation_id`, matching user/cart/`quoted_total`/`cart_snapshot_hash`, pending/unused, and unexpired (`HIGH_VALUE_CONFIRMATION_REQUIRED`, `INVALID_HIGH_VALUE_CONFIRMATION`, `HIGH_VALUE_CONFIRMATION_MISMATCH`, `HIGH_VALUE_CONFIRMATION_PRICE_DRIFT`, `HIGH_VALUE_CONFIRMATION_USED`, `HIGH_VALUE_CONFIRMATION_EXPIRED`).

---

## 12. Database Schema & Migration History

### Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o| user_profiles : has
    users ||--o{ carts : owns
    users ||--o{ orders : places
    users ||--o{ order_confirmations : approves
    restaurants ||--o{ dishes : serves
    restaurants ||--o{ carts : scopes
    restaurants ||--o{ orders : fulfills
    carts ||--o{ cart_items : contains
    carts ||--o| orders : converts_to
    carts ||--o{ order_confirmations : previewed_by
    dishes ||--o{ cart_items : referenced_by
    dishes ||--o{ order_items : ordered_as
    orders ||--o{ order_items : includes
    orders ||--o{ order_confirmations : confirmed_by
    order_confirmations ||--o{ order_confirmations : parent_of
```

Key dataset constraints preserved in PostgreSQL 17:
- Original string PKs: `restaurants.id` (`R001`–`R120`), `dishes.id` (`D0001`–`D3000`).
- `dishes.spice_level` allows `0–5` (dataset contains `430` dishes with `0`).
- `(restaurant_id, name)` on `dishes` is **not** unique (`882` duplicate names within the same restaurant).
- `allergens` uses PostgreSQL `JSONB` with a `JSON` fallback for SQLite test runs.
- `carts` carries partial unique index `uq_carts_user_active` on `user_id WHERE status = 'active'`.
- `order_confirmations.order_id` is nullable so preview confirmations exist before an order is created.

### Alembic Migrations (`backend/alembic/versions/`)

| Revision | Down Revision | Summary |
|---|---|---|
| `0001_initial_schema` | `None` | Initial 9-table schema (`users`, `user_profiles`, `restaurants`, `dishes`, `carts`, `cart_items`, `orders`, `order_items`, `order_confirmations`) |
| `0002_order_lifecycle` | `0001_initial_schema` | Nullable `order_confirmations.order_id` for preview-before-order + lifecycle timestamps on `orders` |
| `0003_high_value_confirmations` | `0002_order_lifecycle` | Links distinct secondary high-value confirmations to their parent preview confirmation (`parent_confirmation_id`) |
| `0004_unique_active_cart` | `0003_high_value_confirmations` | Partial unique index `uq_carts_user_active` enforcing one active cart per user |
| `0005_order_confirmation_snapshot` | `0004_unique_active_cart` | Adds nullable `order_confirmations.cart_snapshot_hash` (`VARCHAR(64)`) binding confirmations to SHA-256 cart snapshots |

Current verified local database revisions:
- **`twiggy_genie` (primary local DB):** `0005_order_confirmation_snapshot` *(existing records preserved; legacy confirmations have `NULL` `cart_snapshot_hash` and require a fresh preview before placement)*
- **`twiggy_genie_eval`:** `0005_order_confirmation_snapshot`
- **`twiggy_genie_test`:** Migration state not verified in this update
- **Deployment / other environments:** Not assumed migrated — apply `alembic upgrade head` before running this backend against any database prior to `0005`.

---

## 13. SSE Streaming & Frontend Cancellation / Session Protection

- **Backend (`POST /agent/chat/stream`, `AgentOrchestrator.stream_chat()`):**
  - Pre-checks `conversation_id` ownership before opening the SSE response so unauthorized access returns HTTP `403`.
  - Runs `self.chat()` and emits SSE events: `meta`, `tool_call` (one per trace), `token` (`48`-character slices of the final reply), and `done` — or `event: error` on `AgentProviderError`.
  - *Note:* Token streaming is currently simulated post-completion rather than streamed incrementally from the LLM provider, and non-`AgentProviderError` exceptions are not currently caught inside `stream_chat()`.
- **Frontend (`streamAgentChat()` in `api.ts` + `useChatStore.ts`):**
  - Creates a dedicated `AbortController` per request with `DEFAULT_CHAT_STREAM_TIMEOUT_MS = 90_000` and forwards external abort signals.
  - Cleans up timers and abort event listeners in `finally`.
  - Invokes `onIncomplete` if the SSE stream ends without `done` or `error`, preventing the assistant bubble from sticking on `"Thinking..."`.
  - Increments `sessionEpoch` on `resetConversation()` (called on logout/new chat/session reset) and guards every stream callback and `finally` block with `isStale()` / `runEpoch === sessionEpoch` so old streams cannot mutate a newer session.

---

## 14. Evaluation Framework & Isolated Evaluation Database

- **Token endpoint (`POST /api/eval/token`):** Creates a fresh synthetic user (`eval-<uuid>@eval.example.com`) with an Argon2id-hashed random password and normalized allergens (`backend/app/schemas/eval.py`). Returns both `token` and `access_token` with the identical JWT (backward-compatible contract), rate-limited in-memory via `EVAL_TOKEN_RATE_LIMIT_PER_MINUTE`.
- **Scenario suite (`evaluation/`):**
  - `scenarios.json` contains `61` scenarios mapping `34` distinct original intent IDs from `backend/data/seed/intents.json`.
  - Staged M6 batches: `scenarios_m6_stage1.json`, `scenarios_m6_stage1_retry.json`, `scenarios_m6_it01_only.json`, `scenarios_m6_stage2.json` (`8`), `scenarios_m6_stage3.json` (`13`), `scenarios_m6_stage4.json` (`8`), plus `scenarios_ga05.json`.
- **Runner (`evaluation/run_evals.py`) & metrics (`evaluation/metrics.py`):**
  - Evaluates against real HTTP endpoints (`/api/eval/token`, `/agent/chat`, `/cart`, `/orders`, `/profile`) and checks backend state — not just reply text.
  - **Never replays `POST /agent/chat`** after HTTP 429 or ambiguous failures (preventing duplicate cart mutations); `--max-retries` is retained for CLI compatibility only.
  - Writes atomic incremental checkpoints to `evaluation/results/checkpoints/checkpoint_<timestamp>_<id>.json` and final reports to `evaluation/results/eval_<timestamp>.{json,md}` (offline inspection/export supported via `--inspect-checkpoint` and `--export-checkpoint`; export aggregates stored statuses without re-scoring).
  - Cost estimation remains `null` (`status: "usage_only_no_pricing"`) because no official Groq pricing source has been verified.
- **Database isolation:** Process-level `DATABASE_URL` overrides `backend/.env` in Pydantic Settings. All M6 live evaluations ran against `twiggy_genie_eval` (`0005_order_confirmation_snapshot`), leaving primary `twiggy_genie` untouched during evaluation (at `0004_unique_active_cart` during M6; subsequently migrated locally to `0005_order_confirmation_snapshot`).

---

## 15. Automated Testing & M6 Live Evaluation Results

### Automated Tests (Non-LLM)

- **Backend pytest (`backend/tests/`, 14 modules, `conftest.py` isolated to temp SQLite unless `TEST_DATABASE_URL` is set):** `173 passed, 2 skipped, 0 failed, 2 warnings in 89.68s`.
- **PostgreSQL snapshot integration test (`twiggy_genie_eval`, savepoint-rolled-back):** `7/7 passed` (unchanged placement, modified cart rejected, same-total swap/price drift rejected, legacy `NULL` hash rejected, expired confirmation rejected, reuse rejected; cleanup verified).
- **Frontend Vitest + React Testing Library (`frontend/src/test/app.test.tsx`):** `17 passed (17)`.
- **Frontend TypeScript (`tsc --noEmit`) & Vite build (`vite build`):** Exit `0`.

### M6 Live Evaluation (Groq / `openai/gpt-oss-120b` on `twiggy_genie_eval`)

| Run | Delay (s) | Passed | Rate-Limited (429) | Constraint Violation Rate | Total Tokens | Tool Calls | Cost Status |
|---|---:|---:|---:|---:|---:|---:|---|
| **Stage 2** (`eval_20261225T043032Z`) | 35 | `6/8` (75.0%) | `2` (`IT-08`, `IT-09`) | `0.0%` | `25,160` | `10` | `usage_only_no_pricing` |
| **Stage 3** (`eval_20261225T044702Z`) | 70 | `13/13` (100.0%) | `0` | `0.0%` | `59,198` | `25` | `usage_only_no_pricing` |
| **Stage 4** (`eval_20261225T054617Z`) | 70 | `8/8` (100.0%) | `0` | `0.0%` | `32,680` | `14` | `usage_only_no_pricing` |

- **Prior verified original intents `[1, 3, 4, 5, 6]`:** `IT-01` (`eval_20261224T162646Z`), `GA-02` (`eval_20261222T174306Z`, pre-M2.3/M2.4), `IT-04` & `GA-05` (`eval_20261224T154903Z`), `IT-06` (`eval_20261224T153848Z`).
- **Cumulative distinct live-verified original intents:** **`32/40` (`80.0%`)** — `[1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14, 16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 30, 31, 32, 33, 35, 36, 37, 38, 39]`.
- **Rate-limited and unverified (`2/40`):** `[8, 9]` (`IT-08`, `IT-09` hit Groq 8K TPM HTTP 429 in Stage 2 and remain **unverified**).
- **Unmapped in `evaluation/scenarios.json` (`6/40`):** `[10, 15, 20, 29, 34, 40]`.
- **Qualitative observations:** `IT-14`, `IT-21`, and `IT-35` presented preview summaries in prose without calling `preview_order`; `IT-38` issued three repeated `get_menu` calls with `exclude_allergens: ["soy"]` before reporting `D2277` unavailable; `IT-24` asked whether to add the filtered dish anyway (cart remained empty); `IT-31` passed `veg_type: "veg"` in a follow-up `search_restaurants` call.
- **Note on report artifacts:** `evaluation/results/*` is gitignored (`.gitignore:37`), so generated `eval_*.{json,md}` and checkpoint files exist locally unless explicitly tracked.

---

## 16. Known Limitations & Non-Production-Ready Components

- **Not certified production-ready:** Local `twiggy_genie` and `twiggy_genie_eval` are verified at `0005_order_confirmation_snapshot`, but test/deployment environments are not assumed migrated; run `alembic upgrade head` before deploying this backend, and note legacy confirmations with `NULL` `cart_snapshot_hash` fail closed until a fresh preview is created.
- **In-memory state:** `ConversationStore` and `POST /api/eval/token` rate limiting are single-process in-memory stores with no persistence across restarts or multi-worker sharing.
- **Simulated SSE streaming:** `stream_chat()` executes the full turn before emitting `48`-char reply chunks and only catches `AgentProviderError`.
- **Unverified LLM coverage & pricing:** `IT-08` and `IT-09` remain rate-limited/unverified; 6 original intents are unmapped; Groq pricing is unverified (`usage_only_no_pricing`).
- **MCP tool surface:** Exactly 8 MCP tools are exposed (no `remove_from_cart` MCP tool; item removal uses the REST API / cart UI).
- **Minor code discrepancies observed during audit:**
  - `backend/app/agent/orchestrator.py` uses `total_tok or (total_in + total_out)`, which can under-report mixed integer/`None` `total_tokens` across rounds.
  - `backend/app/guardrails/agent_guardrails.py` pops `limit`/`offset` without an `offset == 0` guard.
  - `backend/app/api/routes/agent.py` contains a stale docstring referencing `"Gemini agent"` despite Groq being the default provider.
  - `frontend/src/pages/HomePage.tsx` exists on disk but is unmounted in `frontend/src/App.tsx`.
- **Live Gemini key:** Phase 6 probe returned `401 UNAUTHENTICATED` (`ACCESS_TOKEN_TYPE_UNSUPPORTED`) for the environment key; safe `502` handling was verified.
