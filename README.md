# WorkMind AI

WorkMind AI helps a team keep its projects, tasks, meetings and documents in one place, with an AI assistant that answers questions about them.

- **Assistant:** ask about your tasks, projects and documents. Answers show their sources, and nothing changes until you confirm it.
- **Documents:** upload PDF, Word, text or Markdown files and ask questions about them.
- **Meetings:** paste your notes, and the AI suggests tasks for you to approve.
- **Projects and tasks:** members, roles, due dates, a board view and progress.
- **Reports and stand-ups:** the numbers come from the database, and the AI writes the text.

**Built with:** FastAPI, PostgreSQL, LangGraph, Google Gemini, FAISS and Streamlit.

**On this page:** [Screenshots](#screenshots) · [Setup](#setup) · [Try it](#try-it-in-the-browser) · [Admin commands](#admin-commands) · [API](#api-so-far) · [Project layout](#project-layout)

## Screenshots

**Home:** what needs your attention today

![Home page with task counts, an overdue task and project progress](docs/images/home.png)

| | |
|---|---|
| **Assistant:** says so when the documents don't have the answer<br>![Assistant page answering a question](docs/images/assistant.png) | **Projects:** progress at a glance<br>![Projects page with a card for each project](docs/images/projects.png) |
| **Tasks:** the most urgent first<br>![Tasks page grouped by urgency](docs/images/tasks.png) | **Meetings:** notes turned into tasks<br>![Meetings page listing action items and the tasks created](docs/images/meetings.png) |
| **Documents:** the files the assistant reads<br>![Documents page with three files ready](docs/images/documents.png) | **Users:** roles and access, for admins<br>![Users page listing people and their roles](docs/images/users.png) |

## Setup

Everything runs on your own computer; Docker isn't needed. The steps are written for **Ubuntu 24.04**, either on its own or inside Windows.

**You need:**
- Python 3.11 or newer and PostgreSQL 14 or newer (step 1 installs both)
- About 3 GB of free disk space, and an internet connection for the first run
- A free Gemini API key for the AI features, from [Google AI Studio](https://aistudio.google.com/apikey)

### 0. Windows only: install Ubuntu

In PowerShell, run this, restart if asked, then open **Ubuntu** from the Start menu:

```powershell
wsl --install -d Ubuntu-24.04
```

Run every command below in the Ubuntu window.

### 1. Install the tools

```bash
sudo apt update
sudo apt install -y git python3 python3-venv postgresql
sudo service postgresql start
```

### 2. Download the project

```bash
cd ~
git clone https://github.com/Gajendra145628/workmind_ai.git
cd workmind_ai
```

Run the remaining steps from this `workmind_ai` folder.

### 3. Create the database

```bash
sudo -u postgres psql < scripts/db/setup-local.sql
```

This creates a `workmind` database user and two databases: `workmind` for the app and `workmind_test` for the tests. The password is `workmind`, which is only suitable for your own computer.

### 4. Install the Python packages

```bash
python3 -m venv ~/.venvs/workmind
source ~/.venvs/workmind/bin/activate
pip install -r requirements-dev.txt
```

This is a large download and can take several minutes. Your prompt now starts with `(workmind)`. In every new terminal, run the `source` line again before using the commands below.

### 5. Add your settings

Create your settings file and give it a random login secret:

```bash
cp .env.example .env
sed -i "s|^JWT_SECRET=.*|JWT_SECRET=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')|" .env
```

Then open it with `nano .env` and change these lines:

| Setting | What to put |
|---|---|
| `GEMINI_API_KEY` | Your Gemini key. Without one, the app works but AI answers say they aren't configured. |
| `TIMEZONE` | Your timezone, such as `Asia/Kolkata`. It decides when a task is overdue. |

Save with `Ctrl+O`, `Enter`, then `Ctrl+X`. **Never commit or share `.env`**: it holds your key.

### 6. Create the tables and the first admin

```bash
alembic upgrade head
bash scripts/workmind.sh create-admin
```

It asks for your email, name and a password of at least 8 characters. Nothing appears while you type the password. Accounts created on the sign-in page always start as employees, so this is how you get the first admin.

**Optional: add sample data** to have something to look at. This adds three projects with tasks, documents and a meeting, and prints the sample accounts and their password:

```bash
bash scripts/workmind.sh seed
```

The first run also downloads the search model (about 90 MB). To delete the sample data later, run `bash scripts/workmind.sh unseed`.

### 7. Start the app

```bash
bash scripts/dev.sh
```

Open **http://localhost:8501** and sign in with the admin account from step 6. The API documentation is at http://localhost:8001/docs.

Press `Ctrl+C` to stop the app.

### Starting it again later

```bash
sudo service postgresql start
cd ~/workmind_ai
bash scripts/dev.sh
```

### Updating to a newer version

```bash
git pull
source ~/.venvs/workmind/bin/activate
pip install -r requirements-dev.txt
bash scripts/dev.sh        # also applies any database changes
```

## Admin commands

Run these from the `workmind_ai` folder as `bash scripts/workmind.sh <command>`. Add `--help` to see a command's options.

| Command | What it does |
|---|---|
| `create-admin` | Creates an admin account. It asks for the email, name and password. |
| `seed` | Adds the sample projects, tasks, documents and meeting |
| `unseed` | Deletes the sample projects, everything in them, and the sample accounts. It asks first. |
| `reindex` | Rebuilds the document search from the database, for example after restoring a backup. For one project, add `--project-id 3`. Restart the app afterwards. |


<details>
<summary>Other ways to run it</summary>

- **API and UI in separate terminals:** `uvicorn app.main:app --app-dir backend --reload --port 8001` in one, `streamlit run ui/app.py` in the other. The UI finds the API through `WORKMIND_API_URL` (default `http://localhost:8001`).
- **PostgreSQL installed on Windows instead of Ubuntu:** run `psql -U postgres -h localhost -f scripts/db/setup-local.sql` in PowerShell for step 3. WSL reaches it on `localhost` when `networkingMode=mirrored` is set in `.wslconfig`. If you've forgotten the `postgres` password, `scripts/db/reset-postgres-password.ps1` resets it (PostgreSQL 18, Administrator PowerShell).

</details>

## Try it in the browser

1. Sign in as the admin (step 6 of the setup). Open **Users** to see every user.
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
| Assistant | Ask about tasks, metrics, documents; confirm proposed changes | | Ask about everyone's tasks and workload |
| Stand-up | Draft from your own activity, edit, save (one per day) | | |
| Projects | Cards with progress; open one for its overview, members and activity | Create; edit, archive, restore, add/remove members and change their project role, in projects they manage | All projects |
| Tasks | My tasks by urgency, with one-click Start / Mark done, or a project's as a list or board; search; click a task to open it; create for themselves, update their own tasks | Assign, edit, archive | All projects |
| Meetings | Read; add notes; review the items of meetings they added | Review any meeting's items | All projects |
| Reports | Generate and download a project report | | All projects |
| Documents | View | Upload, re-index, delete | All projects |
| Users | | | Change roles, deactivate users |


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
| GET | `/users/{id}/open-work` | ADMIN | Open tasks and projects with no other active manager, checked before deactivating |
| PATCH | `/users/{id}` | ADMIN | Change `role` / `is_active` (audited; admins cannot demote or deactivate themselves; demoting to EMPLOYEE or deactivating also ends the user's project MANAGER roles, and is refused while they are an active project's only manager) |
| POST | `/projects` | PM, ADMIN | Create a project; the creator becomes its MANAGER |
| GET | `/projects` | authenticated | Projects you are a member of (admins: all); `?include_archived=true` |
| GET / PATCH | `/projects/{id}` | member / manager | View / edit a project |
| POST | `/projects/{id}/archive` | manager | Archive (project becomes read-only) |
| POST | `/projects/{id}/restore` | manager | Restore an archived project |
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
| POST | `/me/standup/draft` | authenticated | Draft today's stand-up from my activity since the last working day (plain template if the AI is down); saves nothing |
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
  `bash scripts/workmind.sh reindex [--project-id N]`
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
| `list_people` | **Admins only:** everyone's role, projects and task counts |
| `get_all_tasks` | **Admins only:** tasks across all projects, for one person, unassigned, by status or overdue |
| `get_project_metrics` | Counts, completion %, blocked / overdue / due-soon tasks |
| `generate_project_report` | A project report: exact metrics plus a written summary |
| `summarize_meeting` | Summary, decisions, action items, risks of pasted notes (saves nothing) |
| `update_task_status` | **Proposes** a status change |
| `add_task_update` | **Proposes** a progress note on a task |

- **Confirm before write:** the two write tools only create a *pending action*, after checking
  the change is allowed right now. Nothing changes until you press **Confirm**, which runs the
  normal task service (all rules and the audit log apply). Confirming twice gives 409;
  someone else's action gives 404; a change that's no longer valid fails and stays pending.
- **No impersonation:** tools always run as the signed-in user. The two company-wide tools are
  offered only to admins, and the service refuses everyone else.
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
- **Stand-ups:** a short text to read aloud, drafted from your completed tasks and progress notes since
  the last working day (on Monday, since Friday), your in-progress tasks, and your blocked tasks with
  the reason. Without the AI you get a plain draft from the same facts.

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
  cli.py        admin commands (create-admin, seed, unseed, reindex)
  scripts/      the sample data
ui/
  app.py        Streamlit entry point and navigation
  api_client.py the only HTTP boundary to the API (raises ApiError)
  screens/      login, home, assistant, stand-up, projects, tasks, meetings, reports, documents, admin
  *_widgets.py  pop-ups for tasks, people, projects and documents; task_lists.py the task lists
  views/        pure formatting helpers, one file per topic; widgets.py shared layout pieces; style.py the CSS
scripts/        dev.sh starts API + UI together; workmind.sh runs the admin commands
migrations/   Alembic migrations
tests/        unit/ (no external deps), integration/ (real PostgreSQL),
              ui/ (API client contract + Streamlit AppTest),
              e2e/ (whole flows against a running API)
```

## Conventions

- Services own transactions and write the audit row in the same commit as the change.
- Role and active status are always read from the database on each request. The role claim in the JWT is informational only, so demotions and deactivations take effect immediately.
- Every model change ships with an Alembic migration. `test_models_match_migrations` fails otherwise.
