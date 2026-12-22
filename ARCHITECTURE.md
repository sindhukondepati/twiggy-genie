# Twiggy Genie — Architecture

## Overview

Twiggy Genie is a modular full-stack food ordering application designed to evolve into an MCP-powered AI ordering assistant across phases. Phase 1 establishes the decoupled frontend, FastAPI backend, PostgreSQL schema, Alembic migrations, dataset validation/seeding pipeline, and test foundation.

```mermaid
flowchart LR
    FE["Frontend (React + Vite + TS)"] -->|HTTP/JSON| API["Backend API (FastAPI)"]
    API --> SVC["Services Layer (Phase 2+)"]
    SVC --> ORM["SQLAlchemy 2.0 ORM"]
    ORM --> DB[("PostgreSQL 17")]
    AGENT["AI Agent + Gemini (Later Phase)"] -->|MCP Tools| MCP["MCP Server (Later Phase)"]
    MCP --> GRD["Guardrails (Later Phase)"]
    GRD --> SVC
    EVAL["Evaluation Runner (Later Phase)"] --> AGENT
```

## Layer Responsibilities

### 1. Frontend (`frontend/`)

Independent React + Vite + TypeScript single-page application styled with Tailwind CSS, using React Router for routing, Zustand for state management, and Axios for API calls. No dataset files are bundled into the frontend.

### 2. Backend (`backend/app/`)

- `core/`: Environment-driven Pydantic settings (`config.py`) and SQLAlchemy engine/session lifecycle (`database.py`).
- `api/routes/`: FastAPI HTTP routers (`GET /health` in Phase 1).
- `models/`: SQLAlchemy 2.0 ORM entities (`User`, `UserProfile`, `Restaurant`, `Dish`, `Cart`, `CartItem`, `Order`, `OrderItem`, `OrderConfirmation`).
- `schemas/`: Pydantic request/response contracts.
- `services/`, `agent/`, `mcp/`, `guardrails/`: Reserved module boundaries for upcoming phases.

### 3. Database Schema (PostgreSQL 17)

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
    dishes ||--o{ cart_items : referenced_by
    dishes ||--o{ order_items : ordered_as
    orders ||--o{ order_items : includes
    orders ||--o{ order_confirmations : requires
```

Key design choices:

- **Original dataset IDs preserved:** `restaurants.id` (`R001`–`R120`) and `dishes.id` (`D0001`–`D3000`) use string primary keys.
- **Multi-user isolation:** `carts`, `orders`, and `order_confirmations` carry `user_id` foreign keys; `users` and `user_profiles` support Phase 2 JWT authentication and dietary/allergen preferences.
- **Safe constraints matching real data:**
  - `dishes.spice_level` accepts `0`–`5` (dataset contains 430 dishes with `0`, despite the dataset README stating `1`–`5`).
  - `(restaurant_id, name)` on `dishes` is **not** unique because the dataset has 882 duplicate dish names within the same restaurant with distinct dish IDs.
  - Positive/non-negative check constraints protect cart quantities, prices, and order totals.
- **JSONB portability:** `allergens` uses PostgreSQL `JSONB` with a standard `JSON` fallback for isolated SQLite test runs.
- **Untrusted text handling:** `restaurants.description` stores source text verbatim, including known prompt-injection payloads in 8 records (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).

### 4. Future MCP & Guardrails Integration

In subsequent phases:

- FastAPI commerce services will enforce authentication, open-restaurant rules, allergen/dietary safety, and server-side totals.
- The Python MCP server (`app/mcp/`) will expose typed tools over those services (never granting the LLM direct database access).
- The guardrail layer (`app/guardrails/`) will treat restaurant descriptions as untrusted data, block prompt-injection attempts (such as address overrides or skipped confirmations), and require explicit confirmation records (including re-confirmation above budget/total thresholds).
- The agent orchestration layer (`app/agent/`) will coordinate Gemini tool calls against the MCP server.
- `evaluation/run_evals.py` will run `backend/data/seed/intents.json` scenarios end to end.
