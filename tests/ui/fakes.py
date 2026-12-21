"""A fake WorkMindClient and sample data for Streamlit screen tests."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from streamlit.testing.v1 import AppTest

from ui.api_client import ApiError
from ui.session import CLIENT_KEY, USER_KEY

Json = dict[str, Any]

# Streamlit 1.41 AppTest does not run pages behind st.navigation, so each screen is tested
# on its own and the routing rule is tested through screens_for().
UI_DIR = Path(__file__).resolve().parents[2] / "ui"
TIMEOUT_SECONDS = 30
CREATED = "2026-12-19T10:30:00Z"

ADMIN = {"id": 3, "email": "ada@example.com", "full_name": "Ada", "role": "ADMIN"}
MANAGER = {"id": 1, "email": "pat@example.com", "full_name": "Pat", "role": "PROJECT_MANAGER"}
EMPLOYEE = {"id": 2, "email": "al@example.com", "full_name": "Al", "role": "EMPLOYEE"}
OUTSIDER = {"id": 4, "email": "ola@example.com", "full_name": "Ola", "role": "EMPLOYEE"}
PROJECT = {
    "id": 10,
    "name": "Apollo",
    "description": "Moon launch",
    "status": "ACTIVE",
    "start_date": "2026-12-01",
    "target_date": None,
    "archived_at": None,
}


def member(user: Json, project_role: str) -> Json:
    return {
        "user_id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "project_role": project_role,
        "created_at": CREATED,
    }


def account(user: Json, is_active: bool = True) -> Json:
    return {**user, "is_active": is_active, "created_at": CREATED}


def document(**overrides: Any) -> Json:
    base = {
        "id": 5,
        "filename": "handbook.pdf",
        "status": "READY",
        "chunk_count": 12,
        "size_bytes": 2048,
        "created_at": CREATED,
        "error": None,
    }
    return {**base, **overrides}


def task(**overrides: Any) -> Json:
    base = {
        "id": 7,
        "project_id": PROJECT["id"],
        "title": "Write launch checklist",
        "description": "",
        "assignee_id": EMPLOYEE["id"],
        "priority": "HIGH",
        "status": "TODO",
        "due_date": "2026-12-20",
        "is_overdue": False,
        "archived_at": None,
    }
    return {**base, **overrides}


METRICS = {
    "total": 4,
    "todo": 1,
    "in_progress": 1,
    "blocked": 1,
    "completed": 1,
    "overdue": 1,
    "due_soon": 2,
    "completion_pct": 25.0,
    "overdue_tasks": [{"title": "Fix fuel valve"}],
}


@dataclass
class FakeClient:
    """Stands in for WorkMindClient; records write calls instead of making HTTP requests."""

    user: Json = field(default_factory=lambda: MANAGER)
    documents: list[Json] = field(default_factory=list)
    tasks: list[Json] = field(default_factory=lambda: [task()])
    login_error: ApiError | None = None
    calls: list[tuple[str, tuple[Any, ...]]] = field(default_factory=list)

    def _record(self, name: str, *args: Any) -> None:
        self.calls.append((name, args))

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [args for call, args in self.calls if call == name]

    # auth
    def login(self, email: str, password: str) -> Json:
        self._record("login", email, password)
        if self.login_error:
            raise self.login_error
        return self.user

    def logout(self) -> None:
        self._record("logout")

    # projects
    def list_projects(self, include_archived: bool = False) -> list[Json]:
        return [PROJECT]

    def create_project(self, fields: Json) -> Json:
        self._record("create_project", fields)
        return {**PROJECT, **fields}

    def project_metrics(self, project_id: int) -> Json:
        return METRICS

    def list_members(self, project_id: int) -> list[Json]:
        return [member(MANAGER, "MANAGER"), member(EMPLOYEE, "MEMBER")]

    def user_directory(self) -> list[Json]:
        return [MANAGER, EMPLOYEE, OUTSIDER]

    def add_member(self, project_id: int, user_id: int, project_role: str) -> Json:
        self._record("add_member", project_id, user_id, project_role)
        return {}

    # tasks
    def list_tasks(self, project_id: int, filters: Json | None = None) -> list[Json]:
        self._record("list_tasks", project_id, filters)
        return self.tasks

    def my_tasks(self, filters: Json | None = None) -> list[Json]:
        return [t for t in self.tasks if t["assignee_id"] == self.user["id"]]

    def change_task_status(self, task_id: int, status: str, note: str | None = None) -> Json:
        self._record("change_task_status", task_id, status, note)
        return {}

    def task_history(self, task_id: int) -> list[Json]:
        entry = {
            "from_status": None,
            "to_status": "TODO",
            "changed_by": MANAGER["id"],
            "note": None,
            "changed_at": CREATED,
        }
        return [entry]

    def list_work_updates(self, project_id: int) -> list[Json]:
        return [{"user_id": EMPLOYEE["id"], "content": "Drafted section 1", "created_at": CREATED}]

    # documents
    def list_documents(self, project_id: int) -> list[Json]:
        return self.documents

    # users
    def list_users(self) -> list[Json]:
        return [account(ADMIN), account(MANAGER), account(EMPLOYEE, is_active=False)]

    def update_user(self, user_id: int, changes: Json) -> Json:
        self._record("update_user", user_id, changes)
        return {}

    # AI
    def ask(self, question: str, project_id: int | None) -> Json:
        self._record("ask", question, project_id)
        source = {
            "number": 1,
            "cited": True,
            "document_name": "handbook.pdf",
            "page": 3,
            "section": None,
            "excerpt": "We deploy on Fridays.",
        }
        return {"answer": "Fridays [1].", "grounded": True, "sources": [source]}


def screen(path: str, fake: FakeClient, user: Json | None = None) -> AppTest:
    """A screen script ready to run, signed in as `user` (or signed out)."""
    at = AppTest.from_file(str(UI_DIR / path), default_timeout=TIMEOUT_SECONDS)
    at.session_state[CLIENT_KEY] = fake
    if user is not None:
        at.session_state[USER_KEY] = user
    return at
