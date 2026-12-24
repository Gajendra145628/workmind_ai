"""Small display helpers shared by screens. Pure functions, so they're easy to test."""

from collections.abc import Mapping
from datetime import date
from typing import Any

Row = dict[str, Any]

DOCUMENT_STATUS_BADGES = {
    "READY": "🟢 Ready",
    "PROCESSING": "🟡 Processing",
    "FAILED": "🔴 Failed",
}
TASK_STATUS_NAMES = {
    "TODO": "To do",
    "IN_PROGRESS": "In progress",
    "BLOCKED": "Blocked",
    "COMPLETED": "Completed",
}
_TASK_STATUS_ICONS = {"TODO": "⚪", "IN_PROGRESS": "🔵", "BLOCKED": "🔴", "COMPLETED": "🟢"}
TASK_STATUS_BADGES = {
    status: f"{_TASK_STATUS_ICONS[status]} {name}" for status, name in TASK_STATUS_NAMES.items()
}
PRIORITY_BADGES = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "⬆️ High", "URGENT": "🔥 Urgent"}
PROJECT_STATUSES = ["PLANNED", "ACTIVE", "ON_HOLD", "COMPLETED"]
ROLE_EMPLOYEE = "EMPLOYEE"
ROLE_PROJECT_MANAGER = "PROJECT_MANAGER"
ROLE_ADMIN = "ADMIN"
USER_ROLES = [ROLE_EMPLOYEE, ROLE_PROJECT_MANAGER, ROLE_ADMIN]
PROJECT_ROLE_MEMBER = "MEMBER"
PROJECT_ROLE_MANAGER = "MANAGER"
PROJECT_ROLES = [PROJECT_ROLE_MEMBER, PROJECT_ROLE_MANAGER]
# Mirrors the backend's task rules so the UI only offers moves the API will accept.
ALLOWED_TRANSITIONS = {
    "TODO": ["IN_PROGRESS", "BLOCKED"],
    "IN_PROGRESS": ["BLOCKED", "COMPLETED", "TODO"],
    "BLOCKED": ["IN_PROGRESS", "TODO"],
    "COMPLETED": ["IN_PROGRESS"],
}
UNASSIGNED = "Unassigned"
BYTES_PER_KB = 1024


def human_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB"):
        if size < BYTES_PER_KB:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= BYTES_PER_KB
    return f"{size:.1f} GB"


def timestamp(value: str) -> str:
    """`2026-12-19T10:30:00Z` → `2026-12-19 10:30`."""
    return value[:16].replace("T", " ")


def humanize(value: str) -> str:
    """`PROJECT_MANAGER` → `Project manager`."""
    return value.replace("_", " ").capitalize()


def status_name(status: str) -> str:
    """`IN_PROGRESS` → `In progress`."""
    return TASK_STATUS_NAMES.get(status, humanize(status))


def parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


# --- documents ----------------------------------------------------------------------------------


def document_rows(documents: list[Row]) -> list[Row]:
    """Documents shaped for a table: readable status, size and upload time."""
    return [
        {
            "Name": document["filename"],
            "Status": DOCUMENT_STATUS_BADGES.get(document["status"], document["status"]),
            "Chunks": document["chunk_count"],
            "Size": human_size(document["size_bytes"]),
            "Uploaded": timestamp(document["created_at"]),
            "Problem": document["error"] or "",
        }
        for document in documents
    ]


def any_processing(documents: list[Row]) -> bool:
    return any(document["status"] == "PROCESSING" for document in documents)


NEW_CHAT = 0  # conversation picker value for "start a new conversation"
NEW_CHAT_LABEL = "New chat"
ACTION_PENDING = "PENDING"
ACTION_STATUS_BADGES = {
    ACTION_PENDING: "⏳ Waiting for your OK",
    "CONFIRMED": "✅ Confirmed",
    "REJECTED": "✖️ Rejected",
}


def action_badge(action: Row) -> str:
    return ACTION_STATUS_BADGES.get(action["status"], humanize(action["status"]))


def source_label(source: Row) -> str:
    """e.g. `[2] handbook.pdf · page 3`, or `[1] notes.md · Deployment`."""
    location = f"page {source['page']}" if source["page"] is not None else source["section"]
    label = f"[{source['number']}] {source['document_name']}"
    return f"{label} · {location}" if location else label


# --- projects and people ------------------------------------------------------------------------


def member_rows(members: list[Row]) -> list[Row]:
    return [
        {
            "Name": member["full_name"],
            "Email": member["email"],
            "Project role": humanize(member["project_role"]),
            "Joined": timestamp(member["created_at"]),
        }
        for member in members
    ]


def user_rows(users: list[Row]) -> list[Row]:
    return [
        {
            "ID": user["id"],
            "Name": user["full_name"],
            "Email": user["email"],
            "Role": humanize(user["role"]),
            "Active": "✅" if user["is_active"] else "🚫",
            "Joined": timestamp(user["created_at"]),
        }
        for user in users
    ]


def names_by_id(members: list[Row]) -> dict[int, str]:
    return {member["user_id"]: member["full_name"] for member in members}


def changed_fields(original: Mapping[str, Any], edited: Mapping[str, Any]) -> Row:
    """Only the fields the user actually changed, so PATCH requests stay minimal."""
    return {key: value for key, value in edited.items() if original.get(key) != value}


# --- tasks --------------------------------------------------------------------------------------


def task_rows(tasks: list[Row], names: Mapping[int, str]) -> list[Row]:
    return [
        {
            "ID": task["id"],
            "Title": task["title"],
            "Status": TASK_STATUS_BADGES.get(task["status"], task["status"]),
            "Priority": PRIORITY_BADGES.get(task["priority"], task["priority"]),
            "Assignee": names.get(task["assignee_id"], UNASSIGNED),
            "Due": task["due_date"] or "",
            "Overdue": "⚠️" if task["is_overdue"] else "",
        }
        for task in tasks
    ]


def by_id(items: list[Row]) -> dict[int, Row]:
    """Index rows by `id`, so selectboxes can hold stable ids instead of whole dicts."""
    return {item["id"]: item for item in items}


def task_label(task: Row) -> str:
    return f"#{task['id']} {task['title']}"


def history_rows(history: list[Row], names: Mapping[int, str]) -> list[Row]:
    return [
        {
            "When": timestamp(entry["changed_at"]),
            "From": status_name(entry["from_status"]) if entry["from_status"] else "(created)",
            "To": status_name(entry["to_status"]),
            "By": names.get(entry["changed_by"], "Someone"),
            "Note": entry["note"] or "",
        }
        for entry in history
    ]


# --- meetings -----------------------------------------------------------------------------------

ITEM_PROPOSED = "PROPOSED"
ACTION_ITEM_BADGES = {
    ITEM_PROPOSED: "📝 Proposed",
    "CONFIRMED": "✅ Task created",
    "REJECTED": "✖️ Rejected",
}


def meeting_label(meeting: Row) -> str:
    return f"{meeting['title']} · {timestamp(meeting['created_at'])}"


def proposed_items(meeting: Row) -> list[Row]:
    return [item for item in meeting["action_items"] if item["status"] == ITEM_PROPOSED]


def reviewed_items(meeting: Row) -> list[Row]:
    return [item for item in meeting["action_items"] if item["status"] != ITEM_PROPOSED]


def action_item_rows(items: list[Row], names: Mapping[int, str]) -> list[Row]:
    return [
        {
            "Action item": item["title"],
            "Owner": names.get(item["owner_id"]) or item["owner_text"] or UNASSIGNED,
            "Due": item["due_date"] or "",
            "Status": ACTION_ITEM_BADGES.get(item["status"], humanize(item["status"])),
            "Task": f"#{item['task_id']}" if item["task_id"] else "",
        }
        for item in items
    ]


# --- reports ------------------------------------------------------------------------------------


def task_summary_rows(tasks: list[Row], names: Mapping[int, str]) -> list[Row]:
    """Compact task rows for reports (task summaries have no overdue flag)."""
    return [
        {
            "ID": task["id"],
            "Title": task["title"],
            "Status": TASK_STATUS_BADGES.get(task["status"], task["status"]),
            "Priority": PRIORITY_BADGES.get(task["priority"], task["priority"]),
            "Assignee": names.get(task["assignee_id"], UNASSIGNED),
            "Due": task["due_date"] or "",
        }
        for task in tasks
    ]


def report_markdown(project_name: str, report: Row) -> str:
    """The report as a Markdown file: the numbers first, then the narrative if there is one."""
    m = report["metrics"]
    lines = [
        f"# {project_name} status report ({m['as_of']})",
        "",
        f"- Tasks: {m['total']} ({m['completion_pct']}% complete)",
        f"- To do: {m['todo']} · In progress: {m['in_progress']} · Blocked: {m['blocked']}"
        f" · Completed: {m['completed']}",
        f"- Overdue: {m['overdue']} · Due soon: {m['due_soon']}",
    ]
    if report["narrative"]:
        lines += ["", report["narrative"]]
    return "\n".join(lines) + "\n"
