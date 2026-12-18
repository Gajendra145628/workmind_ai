# WorkMind AI

Employee Knowledge & Task Intelligence Platform: a FastAPI + PostgreSQL backend with an AI assistant (LangGraph + Gemini), document Q&A (local embeddings + FAISS), and a Streamlit UI.

The build plan and progress tracker are in [ROADMAP.md](ROADMAP.md).

## Status

| Area | State |
|---|---|
| Foundation: config, logging, DB, migrations, CI | ✅ Done |
| Auth: register, login (JWT), roles, admin user management, audit log | ✅ Done |
| Projects, tasks, metrics | ⏳ Next |
| Knowledge base, RAG, meetings, reports, assistant, UI | ⏳ Planned |

## Local setup

Everything runs locally; Docker is not required. Requirements: Python 3.11+ and PostgreSQL 14+. On Windows, run the Python side inside WSL. With WSL `networkingMode=mirrored`, WSL's `localhost` reaches a PostgreSQL running on Windows.

```bash
# 1. Database (once, as a PostgreSQL superuser). If you don't know the postgres password, run
#    scripts/db/reset-postgres-password.ps1 from an Administrator PowerShell instead.
psql -U postgres -h localhost -f scripts/db/setup-local.sql

# 2. Python environment (in WSL, keep the venv on the Linux filesystem for speed)
python3 -m venv ~/.venvs/workmind
source ~/.venvs/workmind/bin/activate
pip install -r requirements-dev.txt

# 3. Configuration
cp .env.example .env        # then set JWT_SECRET to a long random value

# 4. Migrate and create the first admin (self-registration only creates EMPLOYEE accounts)
alembic upgrade head
PYTHONPATH=backend python -m app.scripts.create_admin --email admin@example.com --name "Admin"

# 5. Run the API: Swagger UI at http://localhost:8000/docs
uvicorn app.main:app --app-dir backend --reload
```

## Tests

```bash
python -m pytest                    # unit + integration
python -m pytest tests/unit         # no database needed
python -m pytest --cov              # with coverage
ruff check . && ruff format --check .
```

Integration tests use `TEST_DATABASE_URL` (default `postgresql+psycopg://workmind:workmind@localhost:5432/workmind_test`). **That database is dropped and re-created on every run.** If it is unreachable, integration tests are skipped locally. CI sets `REQUIRE_DB=1`, which makes them fail instead.

## API (so far)

All routes are under `/api/v1` except health checks.

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/health`, `/health/ready` | anyone | Liveness / DB readiness |
| POST | `/auth/register` | anyone | Create an EMPLOYEE account |
| POST | `/auth/login` | anyone | OAuth2 password form (`username` = email), returns a JWT |
| GET | `/users/me` | authenticated | Current user |
| GET | `/users` | ADMIN | List users |
| PATCH | `/users/{id}` | ADMIN | Change `role` / `is_active` (audited; admins cannot demote or deactivate themselves) |

## Project layout

```
backend/app/
  core/       config, security (bcrypt, JWT), errors, JSON logging
  db/         SQLAlchemy base + session
  models/     ORM models
  schemas/    Pydantic request/response models
  services/   business logic (no FastAPI imports; raises domain errors)
  api/        dependencies (auth/RBAC) and routers
  scripts/    ops commands (create_admin)
migrations/   Alembic migrations
tests/        unit/ (no external deps) and integration/ (real PostgreSQL)
```

## Conventions

- Services own transactions and write the audit row in the same commit as the change.
- Role and active status are always read from the database on each request. The role claim in the JWT is informational only, so demotions and deactivations take effect immediately.
- Every model change ships with an Alembic migration. `test_models_match_migrations` fails otherwise.
