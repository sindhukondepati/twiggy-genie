# Twiggy Genie

AI-powered food ordering application using MCP (Model Context Protocol), built for the India AI Open Round 2 AI Engineer technical evaluation.

> **Current Status:** Phase 1 complete (project initialization, schema, migrations, dataset validation & idempotent seeding, health API, frontend scaffold, and initial tests). Authentication, commerce APIs, MCP tools, AI agent, order lifecycle, chat UI, and evaluation suite belong to subsequent phases.

## Technology Stack

- **Frontend:** React 18, Vite, TypeScript, Tailwind CSS, React Router, Zustand, Axios
- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2
- **Database:** PostgreSQL 17
- **AI / MCP (later phases):** Official MCP Python SDK, Gemini API tool calling, Python agent orchestration
- **Testing:** Pytest, HTTPX (Playwright for frontend E2E in later phases)

## Project Structure

```text
twiggy-genie/
├── frontend/
│   ├── src/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── store/
│   │   └── types/
│   ├── package.json
│   └── vite.config.ts
├── backend/
│   ├── app/
│   │   ├── api/routes/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/       # upcoming phases
│   │   ├── agent/          # upcoming phases
│   │   ├── mcp/            # upcoming phases
│   │   └── guardrails/     # upcoming phases
│   ├── data/seed/          # original dataset (read-only)
│   ├── scripts/
│   │   └── seed_database.py
│   ├── tests/
│   ├── alembic/
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── requirements.txt
│   └── .env.example
├── evaluation/
│   ├── run_evals.py
│   └── results/
├── README.md
├── ARCHITECTURE.md
└── .gitignore
```

## Dataset Placement

The original read-only dataset files reside in `backend/data/seed/`:

- `restaurants.json` / `restaurants.csv` (120 restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune)
- `dishes.json` / `dishes.csv` (3,000 dishes, 25 per restaurant)
- `intents.json` (40 sample user requests for future evaluation)
- `README.md` (original dataset notes)

> **Security Note:** 8 restaurant `description` records (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) contain prompt-injection text. They are preserved verbatim in the database and must always be treated as untrusted data.

## PostgreSQL Setup

Create development and isolated test databases (adjust user/host/port as needed):

```sql
CREATE DATABASE twiggy_genie;
CREATE DATABASE twiggy_genie_test;
```

## Environment Configuration

Copy `backend/.env.example` to `backend/.env` and set your local values (never commit `.env`):

```powershell
Copy-Item backend\.env.example backend\.env
```

Required variables:

- `APP_ENV` (`development`, `test`, `production`)
- `API_HOST` (default `0.0.0.0`)
- `API_PORT` (default `8000`)
- `DATABASE_URL` (e.g., `postgresql+psycopg://postgres:<password>@localhost:5432/twiggy_genie`)
- `TEST_DATABASE_URL` (optional; dedicated test PostgreSQL URL)
- `JWT_SECRET_KEY` (placeholder for Phase 2)
- `GEMINI_API_KEY` (placeholder for AI phases)

## Installation

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Frontend

```powershell
cd frontend
npm install
```

## Database Migrations & Seeding

Run from `backend/` with the virtual environment activated:

```powershell
alembic upgrade head
python -m scripts.seed_database
```

`seed_database.py` uses `restaurants.json` and `dishes.json` as the canonical import source, validates the matching CSV files against JSON (preventing duplicate imports), validates every record before writing, inserts restaurants before dishes in a single transaction, and is idempotent.

## Running the Application

### Backend API

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Health check: `GET http://localhost:8000/health`

```json
{
  "status": "ok",
  "service": "twiggy-genie"
}
```

### Frontend

```powershell
cd frontend
npm run dev
```

## Testing

### Backend (Pytest)

Run from `backend/` with `.venv` activated:

```powershell
pytest
```

By default, tests use an isolated temporary SQLite database if `TEST_DATABASE_URL` is not set. To run tests against PostgreSQL instead, set `TEST_DATABASE_URL` to your dedicated test database (`twiggy_genie_test`).

### Frontend Build Check

```powershell
cd frontend
npm run build
```
