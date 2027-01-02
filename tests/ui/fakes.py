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
        "account_role": user["role"],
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


SOURCE = {
    "number": 1,
    "cited": True,
    "document_name": "handbook.pdf",
    "page": 3,
    "section": None,
    "excerpt": "We deploy on Fridays.",
}


def action(**overrides: Any) -> Json:
    base = {
        "id": 30,
        "kind": "UPDATE_TASK_STATUS",
        "summary": "Move task #7 'Write launch checklist' from TODO to IN_PROGRESS",
        "payload": {},
        "status": "PENDING",
        "created_at": CREATED,
        "resolved_at": None,
    }
    return {**base, **overrides}


def chat_message(role: str, content: str, **extra: Any) -> Json:
    return {
        "id": 0,
        "role": role,
        "content": content,
        "sources": [],
        "actions": [],
        "created_at": CREATED,
        **extra,
    }


def action_item(**overrides: Any) -> Json:
    base = {
        "id": 50,
        "meeting_id": 60,
        "title": "Book the launch pad",
        "owner_text": "Al",
        "owner_id": EMPLOYEE["id"],
        "due_date": "2027-01-10",
        "evidence": "Al will book the pad by Jan 10.",
        "status": "PROPOSED",
        "task_id": None,
    }
    return {**base, **overrides}


def meeting(**overrides: Any) -> Json:
    base = {
        "id": 60,
        "project_id": PROJECT["id"],
        "title": "Launch sync",
        "notes": "Al will book the pad by Jan 10.",
        "summary": "We planned the launch.",
        "decisions": ["Launch in January"],
        "risks": [],
        "open_questions": ["Weather?"],
        "created_by": MANAGER["id"],
        "created_at": CREATED,
        "action_items": [action_item()],
    }
    return {**base, **overrides}


def standup(**overrides: Any) -> Json:
    base = {
        "id": 70,
        "user_id": EMPLOYEE["id"],
        "standup_date": "2026-12-23",
        "content": "Yesterday: tested the valve.",
        "created_at": CREATED,
        "updated_at": CREATED,
    }
    return {**base, **overrides}


METRICS = {
    "project_id": PROJECT["id"],
    "as_of": "2026-12-24",
    "total": 4,
    "todo": 1,
    "in_progress": 1,
    "blocked": 1,
    "completed": 1,
    "overdue": 1,
    "due_soon": 2,
    "completion_pct": 25.0,
    "overdue_tasks": [task(id=8, title="Fix fuel valve")],
    "blocked_tasks": [task(status="BLOCKED")],
    "due_soon_tasks": [],
}
REPORT = {
    "metrics": METRICS,
    "narrative": "Apollo is mostly on track.",
    "narrative_error": None,
    "generated_at": CREATED,
}
DASHBOARD = {
    "as_of": "2026-12-24",
    "open_task_counts": {"TODO": 2, "IN_PROGRESS": 1, "BLOCKED": 0},
    "overdue_tasks": [task(title="Fix fuel valve")],
    "due_soon_tasks": [],
    "projects": [PROJECT],
    "recent_work_updates": [
        {"id": 90, "project_id": PROJECT["id"], "content": "Costs $5 to $9", "created_at": CREATED}
    ],
}
DRAFT = {
    "standup_date": "2026-12-24",
    "draft": "**Yesterday**\n- Tested the valve",
    "ai_generated": True,
    "facts": {},
}


@dataclass
class FakeClient:
    """Stands in for WorkMindClient; records write calls instead of making HTTP requests."""

    user: Json = field(default_factory=lambda: MANAGER)
    documents: list[Json] = field(default_factory=list)
    refused_files: list[str] = field(default_factory=list)
    tasks: list[Json] = field(default_factory=lambda: [task()])
    login_error: ApiError | None = None
    me_error: ApiError | None = None
    update_error: ApiError | None = None
    dashboard_data: Json = field(default_factory=lambda: DASHBOARD)
    accounts: list[Json] = field(
        default_factory=lambda: [account(ADMIN), account(MANAGER), account(EMPLOYEE, False)]
    )
    work_left: Json = field(default_factory=lambda: {"open_tasks": 0, "only_manager_of": []})
    conversations: list[Json] = field(default_factory=list)
    messages: list[Json] = field(default_factory=list)
    reply: Json = field(
        default_factory=lambda: chat_message("ASSISTANT", "Fridays [1].", sources=[SOURCE])
    )
    meetings: list[Json] = field(default_factory=list)
    report: Json = field(default_factory=lambda: REPORT)
    draft: Json = field(default_factory=lambda: DRAFT)
    standups: list[Json] = field(default_factory=list)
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

    def me(self) -> Json:
        if self.me_error:
            raise self.me_error
        return self.user

    def dashboard(self) -> Json:
        return self.dashboard_data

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

    def restore_project(self, project_id: int) -> Json:
        self._record("restore_project", project_id)
        return PROJECT

    def remove_member(self, project_id: int, user_id: int) -> None:
        self._record("remove_member", project_id, user_id)

    def change_member_role(self, project_id: int, user_id: int, project_role: str) -> Json:
        self._record("change_member_role", project_id, user_id, project_role)
        return {}

    def create_task(self, project_id: int, fields: Json) -> Json:
        self._record("create_task", project_id, fields)
        return task(**fields)

    # tasks
    def list_tasks(self, project_id: int, filters: Json | None = None) -> list[Json]:
        self._record("list_tasks", project_id, filters)
        return self.tasks

    def my_tasks(self, filters: Json | None = None) -> list[Json]:
        return [t for t in self.tasks if t["assignee_id"] == self.user["id"]]

    def get_task(self, task_id: int) -> Json:
        return next(t for t in self.tasks if t["id"] == task_id)

    def update_task(self, task_id: int, changes: Json) -> Json:
        self._record("update_task", task_id, changes)
        return {}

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
        return [
            {
                "id": 91,
                "user_id": EMPLOYEE["id"],
                "content": "Drafted section 1",
                "created_at": CREATED,
            }
        ]

    # documents
    def upload_document(self, project_id: int, filename: str, content: bytes) -> Json:
        if filename in self.refused_files:
            raise ApiError(415, "The file is empty")
        self._record("upload_document", project_id, filename)
        return document(filename=filename)

    def list_documents(self, project_id: int) -> list[Json]:
        return self.documents

    # users
    def list_users(self) -> list[Json]:
        return self.accounts

    def open_work(self, user_id: int) -> Json:
        return self.work_left

    def update_user(self, user_id: int, changes: Json) -> Json:
        if self.update_error:
            raise self.update_error
        self._record("update_user", user_id, changes)
        return {}

    # assistant
    def list_conversations(self) -> list[Json]:
        return self.conversations

    def start_conversation(self) -> Json:
        self._record("start_conversation")
        conversation = {"id": 42, "title": "New conversation"}
        self.conversations.insert(0, conversation)
        return conversation

    def conversation_messages(self, conversation_id: int) -> list[Json]:
        self._record("conversation_messages", conversation_id)
        return self.messages

    def send_message(self, conversation_id: int, content: str) -> Json:
        self._record("send_message", conversation_id, content)
        self.messages += [chat_message("USER", content), self.reply]
        return self.reply

    def confirm_action(self, action_id: int) -> Json:
        self._record("confirm_action", action_id)
        return action(id=action_id, status="CONFIRMED")

    def reject_action(self, action_id: int) -> Json:
        self._record("reject_action", action_id)
        return action(id=action_id, status="REJECTED")

    # meetings
    def list_meetings(self, project_id: int) -> list[Json]:
        return self.meetings

    def submit_meeting(self, project_id: int, title: str, notes: str) -> Json:
        self._record("submit_meeting", project_id, title, notes)
        return meeting(title=title, notes=notes)

    def update_action_item(self, meeting_id: int, item_id: int, changes: Json) -> Json:
        self._record("update_action_item", meeting_id, item_id, changes)
        return meeting()

    def confirm_action_items(self, meeting_id: int, item_ids: list[int]) -> Json:
        self._record("confirm_action_items", meeting_id, item_ids)
        return meeting()

    def reject_action_items(self, meeting_id: int, item_ids: list[int]) -> Json:
        self._record("reject_action_items", meeting_id, item_ids)
        return meeting()

    # reports and stand-ups
    def project_report(self, project_id: int) -> Json:
        self._record("project_report", project_id)
        return self.report

    def draft_standup(self) -> Json:
        self._record("draft_standup")
        return self.draft

    def save_standup(self, content: str) -> Json:
        self._record("save_standup", content)
        return standup(content=content)

    def my_standups(self) -> list[Json]:
        return self.standups


def screen(path: str, fake: FakeClient, user: Json | None = None) -> AppTest:
    """A screen script ready to run, signed in as `user` (or signed out)."""
    at = AppTest.from_file(str(UI_DIR / path), default_timeout=TIMEOUT_SECONDS)
    at.session_state[CLIENT_KEY] = fake
    if user is not None:
        at.session_state[USER_KEY] = user
    return at


def _popup_script(module: str, function: str, arguments: tuple) -> None:  # type: ignore[type-arg]
    import importlib

    getattr(importlib.import_module(module), function)(*arguments)


def popup(module: str, function: str, fake: FakeClient, user: Json, *arguments: Any) -> AppTest:
    """The content of a pop-up, drawn on its own and already run once."""
    kwargs = {"module": module, "function": function, "arguments": arguments}
    at = AppTest.from_function(_popup_script, default_timeout=TIMEOUT_SECONDS, kwargs=kwargs)
    at.session_state[CLIENT_KEY] = fake
    at.session_state[USER_KEY] = user
    at.run()
    assert not at.exception, at.exception
    return at
