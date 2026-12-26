# WorkMind AI

Employee Knowledge & Task Intelligence Platform: a FastAPI + PostgreSQL backend with an AI assistant (LangGraph + Gemini), document Q&A (local embeddings + FAISS), and a Streamlit UI.

The build plan and progress tracker are in [ROADMAP.md](ROADMAP.md).

## Status

| Area | State |
|---|---|
| Foundation: config, logging, DB, migrations, CI | ✅ Done |
| Auth: register, login (JWT), roles, admin user management, audit log | ✅ Done |
| Projects, members, tasks, status history, work updates, metrics, dashboard | ✅ Done |
| Knowledge base: upload, parsing, chunking, local embeddings, FAISS, semantic search | ✅ Done |
| RAG answers with Gemini: cited sources, access-scoped, graceful when the AI is down | ✅ Done |
| Streamlit UI: sign in / register, document upload & management | ✅ Done |
| Streamlit UI: projects & members, tasks & work updates, admin user management | ✅ Done |
| LangGraph assistant: tasks, metrics and documents as tools, confirm-before-write, chat history, Assistant page | ✅ Done |
| Meetings (notes → reviewed action items → tasks), project reports, daily stand-ups | ✅ Done |
| Typer ops CLI, seed data, end-to-end tests | ⏳ Next |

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
cp .env.example .env        # then set JWT_SECRET to a long random value, and GEMINI_API_KEY
                            # (free key: https://aistudio.google.com/apikey; never commit .env)

# 4. Migrate and create the first admin (self-registration only creates EMPLOYEE accounts)
alembic upgrade head
PYTHONPATH=backend python -m app.scripts.create_admin --email admin@example.com --name "Admin"

#    Optional: sample projects, tasks, documents and a meeting (add --remove to delete them)
PYTHONPATH=backend python -m app.scripts.seed_demo

# 5. Run the API and the UI together (Ctrl+C stops both)
bash scripts/dev.sh
#    UI:  http://localhost:8501      API docs (Swagger): http://localhost:8001/docs
```

To run them separately instead: `uvicorn app.main:app --app-dir backend --reload --port 8001` in one
terminal and `streamlit run ui/app.py` in another. The UI calls the API at `WORKMIND_API_URL`
(default `http://localhost:8001`). Without a `GEMINI_API_KEY` everything works except AI answers,
which return a clear "not configured" message.

### Try it in the browser

1. Sign in as the admin (step 4). Open **Users** to see every user.
2. In another browser (or a private window), **Create account** for a colleague.
3. As the admin: on **Users**, make them a *Project manager* (or leave them an employee).
4. On **Projects**, create a project, then add people under **Members** (as MEMBER or MANAGER).
5. On **Documents**, upload files.
6. On **Tasks**, create and assign tasks, move them through statuses (BLOCKED needs a note),
   post progress updates, and watch the project's progress on **Projects**.
7. On **Assistant**, ask things like *"What are my overdue tasks?"*, *"What do the docs say
   about deployment?"* or *"Mark task 12 as in progress"*. Changes appear as a card:
   press **Confirm** to apply them.
8. On **Meetings**, paste meeting notes and press **Analyze notes**. Check the proposed action
   items (owner, due date, title), untick any you don't want, then **Create tasks for selected**.
9. On **Reports**, press **Generate report** for a project; on **Stand-up**, draft today's
   stand-up from your activity, edit it, and save it.

| Screen | Everyone (in their projects) | Project managers | Admins |
|---|---|---|---|
| Home | Your open, overdue and due-soon tasks, your projects' progress, and recent updates | | |
| Assistant | Ask about tasks, metrics, documents; confirm proposed changes | | |
| Stand-up | Draft from your own activity, edit, save (one per day) | | |
| Projects | Cards with progress; open one for its overview, members and activity | Create; edit, archive, add/remove members and change their project role, in projects they manage | All projects |
| Tasks | My tasks by urgency, with one-click Start / Mark done, or a project's as a list or board; search; click a task to open it; create for themselves, update their own tasks | Assign, edit, archive | All projects |
| Meetings | Read; add notes; review the items of meetings they added | Review any meeting's items | All projects |
| Reports | Generate and download a project report | | All projects |
| Documents | View | Upload, re-index, delete | All projects |
| Users | | | Change roles, deactivate users |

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
| GET | `/users/directory` | PM, ADMIN | Active users' id, name, email and role, for adding project members |
| PATCH | `/users/{id}` | ADMIN | Change `role` / `is_active` (audited; admins cannot demote or deactivate themselves; demoting to EMPLOYEE also ends the user's project MANAGER roles) |
| POST | `/projects` | PM, ADMIN | Create a project; the creator becomes its MANAGER |
| GET | `/projects` | authenticated | Projects you are a member of (admins: all); `?include_archived=true` |
| GET / PATCH | `/projects/{id}` | member / manager | View / edit a project |
| POST | `/projects/{id}/archive` | manager | Archive (project becomes read-only) |
| GET / POST | `/projects/{id}/members` | member / manager | List / add members |
| PATCH | `/projects/{id}/members/{user_id}` | manager | Change `project_role` (a project keeps at least one manager) |
| DELETE | `/projects/{id}/members/{user_id}` | manager | Remove a member (not the last manager, not someone with open tasks) |
| GET / POST | `/projects/{id}/tasks` | member | List with filters / create a task |
| GET / POST | `/projects/{id}/work-updates` | member | List / post progress notes |
| GET | `/projects/{id}/metrics` | member | Status counts, overdue, due soon, completion % |
| POST | `/projects/{id}/report` | member | Metrics plus an AI-written summary; `narrative: null` (with `narrative_error`) if the AI is down |
| GET / POST | `/projects/{id}/meetings` | member | List meetings / `{"title", "notes"}`: store notes with an AI summary and *proposed* action items |
| GET | `/meetings/{id}` | member | Meeting with summary, decisions, risks, open questions and action items |
| PATCH | `/meetings/{id}/action-items/{item_id}` | author, manager | Edit a proposed item's `title`, `owner_id`, `due_date` |
| POST | `/meetings/{id}/confirm` | author, manager | `{"item_ids"}`: create a task per item, all or nothing |
| POST | `/meetings/{id}/reject` | author, manager | `{"item_ids"}`: discard proposals |
| GET / PATCH | `/tasks/{id}` | member / manager | View / edit task fields |
| POST | `/tasks/{id}/status` | assignee, manager | Change status (validated transitions; BLOCKED needs a note) |
| POST | `/tasks/{id}/archive` | manager | Archive a task |
| GET | `/tasks/{id}/history` | member | Status change history |
| GET | `/me/tasks` | authenticated | Tasks assigned to me, same filters as project tasks |
| GET | `/me/dashboard` | authenticated | My open-task counts, overdue, due soon, projects, recent updates |
| POST | `/me/standup/draft` | authenticated | Draft today's stand-up from my last 24 h (plain template if the AI is down); saves nothing |
| POST | `/me/standup` | authenticated | `{"content"}`: save today's stand-up (saving again replaces it) |
| GET | `/me/standups` | authenticated | My recent stand-ups |
| POST | `/projects/{id}/documents` | manager | Upload PDF/DOCX/TXT/MD (multipart `file`); returns 202, indexing runs in the background |
| GET | `/projects/{id}/documents` | member | List documents with status (`PROCESSING` / `READY` / `FAILED` + `error`) |
| POST | `/projects/{id}/documents/rebuild-index` | manager | Re-embed all stored chunks into a fresh FAISS index |
| GET / DELETE | `/documents/{id}` | member / manager | View / delete (removes chunks, vectors and the file) |
| POST | `/documents/{id}/reindex` | manager | Re-parse and re-index one document |
| POST | `/search` | authenticated | `{"query", "project_id"?, "k"?}`: semantic search over projects you can read |
| POST | `/rag/ask` | authenticated | `{"question", "project_id"?}`: answer from your documents with numbered, cited sources; 503 `llm_unavailable` if the AI is down |
| GET / POST | `/chat/conversations` | authenticated | Your conversations / start one |
| GET | `/chat/conversations/{id}/messages` | owner | Messages with sources and proposed actions |
| POST | `/chat/conversations/{id}/messages` | owner | `{"content"}`: ask the assistant; returns its answer, sources and `actions` (PENDING) |
| POST | `/actions/{id}/confirm` | owner | Apply a proposed change (409 if already decided) |
| POST | `/actions/{id}/reject` | owner | Discard a proposed change |

Task list filters: `status` (repeatable), `priority`, `assignee_id`, `due_before`, `due_after`, `overdue=true`, `include_archived=true`, `limit`, `offset`.

Non-members get **404** for a project and everything in it, so the API never reveals that a project exists. Admins count as managers of every project.

### Task rules

| From → To | Allowed |
|---|---|
| TODO | IN_PROGRESS, BLOCKED |
| IN_PROGRESS | BLOCKED, COMPLETED, TODO |
| BLOCKED | IN_PROGRESS, TODO |
| COMPLETED | IN_PROGRESS (reopen) |

- **Overdue:** due date before today, not completed, not archived. **Due soon:** due within the next 3 days. "Today" uses the `TIMEZONE` setting (default UTC).
- **Completion %:** completed ÷ total non-archived tasks × 100, rounded to 1 decimal; 0.0 for a project with no tasks.
- Employees can create tasks only for themselves; only managers edit task fields or archive tasks; the assignee or a manager changes status and posts task notes.

### Knowledge base

```
upload → validate (type, size, real file signature, duplicate check) → store as data/uploads/project_<id>/<uuid>.<ext>
       → [background] parse (PDF pages / DOCX + MD headings) → chunk (800 chars, 150 overlap, never across pages/sections)
       → embed locally (all-MiniLM-L6-v2) → FAISS index per project (data/faiss/project_<id>.faiss)
```

- **PostgreSQL is the source of truth.** Chunk text, page and section live in `document_chunks`; the FAISS vector id *is* the chunk id. Any index can be rebuilt from the database:
  `PYTHONPATH=backend python -m app.scripts.rebuild_index [--project-id N]`
- **Access scoping:** search only opens the indexes of projects you can read, and every hit is re-checked against those projects when resolved from the database.
- **Failures are visible:** a document that can't be parsed ends `FAILED` with a reason; an unexpected error leaves no partial chunks or vectors.
- The first real search or upload downloads the embedding model (~90 MB) to the Hugging Face cache. Tests use an offline hashing embedder; `RUN_LIVE_TESTS=1 python -m pytest -m live` runs the real model.

### AI answers (RAG)

```
question → semantic search over your projects (top RAG_TOP_K) → drop matches below RAG_MIN_SCORE
         → none left? answer "I couldn't find this…" without calling the model
         → Gemini answers ONLY from the numbered sources, citing [n]
         → response lists the sources and marks which ones were cited
```

- **No leaks across projects:** only chunks from projects you can read are ever put in the prompt.
- **Prompt-injection aware:** document text is fenced and labelled as untrusted data.
- **Resilient:** transient Gemini errors (429/5xx/timeouts) are retried with backoff; anything else
  becomes a 503 with a readable message, and the rest of the app keeps working.
- Tests use `FakeLLM` (`LLM_PROVIDER=fake`), so they never call a paid API. With a key,
  `RUN_LIVE_TESTS=1 GEMINI_API_KEY=... python -m pytest -m live` runs one real Gemini test.

### AI assistant (LangGraph)

```
your question + recent history (PostgreSQL)
   → agent node: Gemini decides to answer, or to call tools
   → tools node: runs the tools as *you* (same permissions as the API) → back to the agent
   → … at most 6 model calls → answer, sources, proposed changes
```

| Tool | What it does |
|---|---|
| `search_project_documents` | Semantic search over documents you can read; results are numbered sources the answer cites as [n] |
| `get_my_tasks` | Your tasks across projects (status / overdue filters) |
| `get_project_tasks` | One project's tasks, with assignee names |
| `get_project_metrics` | Counts, completion %, blocked / overdue / due-soon tasks |
| `generate_project_report` | A project report: exact metrics plus a written summary |
| `summarize_meeting` | Summary, decisions, action items, risks of pasted notes (saves nothing) |
| `update_task_status` | **Proposes** a status change |
| `add_task_update` | **Proposes** a progress note on a task |

- **Confirm before write:** the two write tools only create a *pending action*, after checking
  the change is allowed right now. Nothing changes until you press **Confirm**, which runs the
  normal task service (all rules and the audit log apply). Confirming twice gives 409;
  someone else's action gives 404; a change that's no longer valid fails and stays pending.
- **No impersonation:** tools are bound to the signed-in user; no tool takes a user id.
- **Errors go back to the model:** no access, bad arguments or a rule violation come back as
  a tool error the assistant explains, instead of failing the turn.
- **History:** questions and answers are stored per conversation (private to you); the last
  20 messages are replayed to the model. If the AI is down, the turn returns 503 and stores nothing.
- `RUN_LIVE_TESTS=1 python -m pytest -m live` (with `GEMINI_API_KEY`) runs one real tool-calling
  conversation against Gemini.

### Meetings, reports and stand-ups

```
notes → Gemini (JSON mode) → validated summary, decisions, action items, risks, open questions
      → stored; action items are PROPOSED, owners matched to project members
      → reviewer edits / rejects / confirms → confirmed items become tasks (one transaction)
```

- **Nothing invented is trusted:** the model's JSON is validated before anything is stored
  (bad output → 502 `llm_bad_output`, nothing saved). A due date is kept only if it's a real
  date; an owner is linked only on an exact name/email or an unambiguous first name.
- **Tasks follow the normal rules:** confirming goes through the task service, so employees
  can still only assign tasks to themselves, and a past due date is refused. If one item can't
  become a task, none do, and every item stays PROPOSED for you to fix.
- **Reports:** every number comes from SQL and is quoted to the model, which only writes prose.
  If the AI is down you still get the numbers.
- **Stand-ups:** drafted from your completed tasks and progress notes of the last 24 hours, your
  in-progress and blocked tasks. Without the AI you get a plain draft from the same facts.

## Project layout

```
backend/app/
  core/         config, security (bcrypt, JWT), errors, clock, JSON logging
  db/           SQLAlchemy base, session, enum column helper
  models/       ORM models (with small domain rules, e.g. task transitions)
  schemas/      Pydantic request/response models
  ai/           LLM boundary (Gemini adapter, fake, unconfigured), prompts, JSON output
                validation, LangGraph agent and its tools
  kb/           parsers, chunker, embedder, FAISS store, file store (all vendor libraries live here)
  repositories/ all SQL queries
  services/     business rules and permissions (no FastAPI imports; raises domain errors)
  api/          dependencies (auth/RBAC) and routers
  scripts/      ops commands (create_admin, seed_demo, rebuild_index)
ui/
  app.py        Streamlit entry point and navigation
  api_client.py the only HTTP boundary to the API (raises ApiError)
  screens/      login, home, assistant, stand-up, projects, tasks, meetings, reports, documents, admin
  *_widgets.py  pop-ups for tasks, people, projects and documents; task_lists.py the task lists
  views.py      pure formatting helpers; widgets.py shared layout pieces; style.py the CSS
scripts/dev.sh  start API + UI together
migrations/   Alembic migrations
tests/        unit/ (no external deps), integration/ (real PostgreSQL),
              ui/ (API client contract + Streamlit AppTest)
```

## Conventions

- Services own transactions and write the audit row in the same commit as the change.
- Role and active status are always read from the database on each request. The role claim in the JWT is informational only, so demotions and deactivations take effect immediately.
- Every model change ships with an Alembic migration. `test_models_match_migrations` fails otherwise.
