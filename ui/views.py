"""Small display helpers shared by screens. Pure functions, so they're easy to test."""

import os
import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

Row = dict[str, Any]

DOCUMENT_STATUS_BADGES = {
    "READY": ":green-background[Ready]",
    "PROCESSING": ":orange-background[Processing]",
    "FAILED": ":red-background[Failed]",
}
TASK_STATUS_NAMES = {
    "TODO": "To do",
    "IN_PROGRESS": "In progress",
    "BLOCKED": "Blocked",
    "COMPLETED": "Completed",
}
STATUS_BLOCKED = "BLOCKED"
STATUS_COMPLETED = "COMPLETED"
PRIORITY_NAMES = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "URGENT": "Urgent"}
# Colours are Streamlit's text markup. Selectboxes and tables show plain names instead.
_PRIORITY_COLOURS = {"LOW": "gray", "HIGH": "orange", "URGENT": "red"}
_STATUS_COLOURS = {"TODO": "gray", "IN_PROGRESS": "blue", "BLOCKED": "red", "COMPLETED": "green"}
_PROJECT_STATUS_COLOURS = {
    "PLANNED": "gray",
    "ACTIVE": "blue",
    "ON_HOLD": "orange",
    "COMPLETED": "green",
}
PROJECT_STATUSES = ["PLANNED", "ACTIVE", "ON_HOLD", "COMPLETED"]
ROLE_EMPLOYEE = "EMPLOYEE"
ROLE_PROJECT_MANAGER = "PROJECT_MANAGER"
ROLE_ADMIN = "ADMIN"
USER_ROLES = [ROLE_EMPLOYEE, ROLE_PROJECT_MANAGER, ROLE_ADMIN]
PROJECT_ROLE_MEMBER = "MEMBER"
PROJECT_ROLE_MANAGER = "MANAGER"
PROJECT_ROLES = [PROJECT_ROLE_MEMBER, PROJECT_ROLE_MANAGER]
_ROLE_COLOURS = {ROLE_PROJECT_MANAGER: "blue", ROLE_ADMIN: "violet", PROJECT_ROLE_MANAGER: "blue"}
# Mirrors the backend's task rules so the UI only offers moves the API will accept.
ALLOWED_TRANSITIONS = {
    "TODO": ["IN_PROGRESS", "BLOCKED"],
    "IN_PROGRESS": ["COMPLETED", "BLOCKED", "TODO"],
    "BLOCKED": ["IN_PROGRESS", "TODO"],
    "COMPLETED": ["IN_PROGRESS"],
}
UNASSIGNED = "Unassigned"
FORMER_MEMBER = "Former member"
ARCHIVED_PROJECT = "Archived project"
OVERDUE = "Overdue"
THIS_WEEK = "Next 7 days"
LATER = "Later"
NO_DUE_DATE = "No due date"
FINISHED = "Completed"
DAYS_PER_WEEK = 7
SAME_YEAR_DAYS = 180  # further away than this, a date needs its year to be clear
NOON = 12
EVENING = 17
TIMEZONE_VARIABLE = "WORKMIND_TIMEZONE"
CODE_SPAN = re.compile(r"(```.*?```|`[^`\n]*`)", re.DOTALL)
BYTES_PER_KB = 1024


def human_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB"):
        if size < BYTES_PER_KB:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= BYTES_PER_KB
    return f"{size:.1f} GB"


def timestamp(value: str) -> str:
    """An API time in the team's timezone: `2026-12-19T10:30:00Z` → `19 Dec 2026, 10:30`."""
    return datetime.fromisoformat(value).astimezone(_timezone()).strftime("%d %b %Y, %H:%M")


def day(value: str) -> str:
    """`2026-12-19` → `19 Dec 2026`."""
    return date.fromisoformat(value).strftime("%d %b %Y")


def friendly_day(value: date, today: date) -> str:
    """`Today`, `Tomorrow`, `Sat 26 Dec` or `7 Jan`, so nobody has to count days."""
    days = (value - today).days
    near = {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}
    if days in near:
        return near[days]
    text = f"{value.day} {value:%b}"
    if 0 < days < DAYS_PER_WEEK:
        return f"{value:%a} {text}"
    return text if abs(days) <= SAME_YEAR_DAYS else f"{text} {value.year}"


def friendly_moment(value: str) -> str:
    """An API time as `Today, 10:30`."""
    moment = datetime.fromisoformat(value).astimezone(_timezone())
    return f"{friendly_day(moment.date(), today())}, {moment:%H:%M}"


def greeting() -> str:
    hour = datetime.now(_timezone()).hour
    if hour < NOON:
        return "Good morning"
    return "Good afternoon" if hour < EVENING else "Good evening"


def today() -> date:
    """Today in the team's timezone, which is what the API uses for due dates."""
    return datetime.now(_timezone()).date()


def _timezone() -> ZoneInfo:
    return ZoneInfo(os.environ.get(TIMEZONE_VARIABLE) or "UTC")


def plain_dollars(text: str) -> str:
    """Escape `$` outside code, or Streamlit renders "$5 and $10" as a math formula."""
    parts = CODE_SPAN.split(text)
    return "".join(
        part if CODE_SPAN.fullmatch(part) else part.replace("$", r"\$") for part in parts
    )


def humanize(value: str) -> str:
    """`PROJECT_MANAGER` → `Project manager`."""
    return value.replace("_", " ").capitalize()


def role_pill(role: str) -> str:
    """An account role or a project role; the ones with extra rights stand out."""
    return f":{_ROLE_COLOURS.get(role, 'gray')}-background[{humanize(role)}]"


def first_name(user: Row) -> str:
    return user["full_name"].split()[0]


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def project_roles_for(account_role: str) -> list[str]:
    """The project roles someone may hold: employees can't be a project's manager."""
    return [PROJECT_ROLE_MEMBER] if account_role == ROLE_EMPLOYEE else PROJECT_ROLES


def status_name(status: str) -> str:
    """`IN_PROGRESS` → `In progress`."""
    return TASK_STATUS_NAMES.get(status, humanize(status))


def status_pill(status: str) -> str:
    return f":{_STATUS_COLOURS.get(status, 'gray')}-background[{status_name(status)}]"


def project_status_pill(status: str) -> str:
    return f":{_PROJECT_STATUS_COLOURS.get(status, 'gray')}-background[{humanize(status)}]"


def project_dates(project: Row) -> str:
    start, target = project["start_date"], project["target_date"]
    if start and target:
        return f"{day(start)} → {day(target)}"
    if target:
        return f"due {day(target)}"
    return f"from {day(start)}" if start else ""


def parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


# --- documents ----------------------------------------------------------------------------------


def document_facts(document: Row) -> str:
    """One line under a document's name: why it failed, or its size and upload time."""
    if document["error"]:
        return document["error"]
    return f"{human_size(document['size_bytes'])} · {timestamp(document['created_at'])}"


def any_processing(documents: list[Row]) -> bool:
    return any(document["status"] == "PROCESSING" for document in documents)


NEW_CHAT = 0  # conversation picker value for "start a new conversation"
NEW_CHAT_LABEL = "New chat"
ACTION_PENDING = "PENDING"
ACTION_STATUS_BADGES = {
    ACTION_PENDING: "Waiting for your OK",
    "CONFIRMED": "Confirmed",
    "REJECTED": "Rejected",
}


def action_badge(action: Row) -> str:
    return ACTION_STATUS_BADGES.get(action["status"], humanize(action["status"]))


def source_label(source: Row) -> str:
    """e.g. `[2] handbook.pdf · page 3`, or `[1] notes.md · Deployment`."""
    location = f"page {source['page']}" if source["page"] is not None else source["section"]
    label = f"[{source['number']}] {source['document_name']}"
    return f"{label} · {location}" if location else label


# --- projects and people ------------------------------------------------------------------------


def active_pill(user: Row) -> str:
    return ":green-background[Active]" if user["is_active"] else ":gray-background[Deactivated]"


def deactivation_warning(user: Row, work: Row) -> str:
    """The question to ask first, or "" when there is nothing to ask.

    The API refuses to deactivate a project's only manager, so there is no question then either.
    """
    if not work["open_tasks"] or work["only_manager_of"]:
        return ""
    open_tasks = plural(work["open_tasks"], "open task")
    return f"{user['full_name']} has {open_tasks}. Deactivate anyway?"


def people_count(users: list[Row]) -> str:
    """e.g. `3 people · 1 employee · 1 project manager · 1 admin`."""
    counts = [
        plural(sum(user["role"] == role for user in users), humanize(role).lower())
        for role in USER_ROLES
    ]
    return " · ".join([f"{len(users)} people", *counts])


def names_by_id(members: list[Row]) -> dict[int, str]:
    return {member["user_id"]: member["full_name"] for member in members}


def changed_fields(original: Mapping[str, Any], edited: Mapping[str, Any]) -> Row:
    """Only the fields the user actually changed, so PATCH requests stay minimal."""
    return {key: value for key, value in edited.items() if original.get(key) != value}


# --- tasks --------------------------------------------------------------------------------------


def by_status(tasks: list[Row]) -> dict[str, list[Row]]:
    """Tasks grouped into board columns; every status has a column, even an empty one."""
    return {
        status: [task for task in tasks if task["status"] == status] for status in TASK_STATUS_NAMES
    }


def by_id(items: list[Row]) -> dict[int, Row]:
    """Index rows by `id`, so selectboxes can hold stable ids instead of whole dicts."""
    return {item["id"]: item for item in items}


def by_urgency(tasks: list[Row], today: date) -> dict[str, list[Row]]:
    """Tasks grouped by when they need attention. Every group is present, even an empty one."""
    groups: dict[str, list[Row]] = {
        name: [] for name in (OVERDUE, THIS_WEEK, LATER, NO_DUE_DATE, FINISHED)
    }
    for task in tasks:
        groups[_urgency(task, today)].append(task)
    return groups


def _urgency(task: Row, today: date) -> str:
    if task["status"] == STATUS_COMPLETED:
        return FINISHED
    due = parse_date(task["due_date"])
    if due is None:
        return NO_DUE_DATE
    if due < today:
        return OVERDUE
    return THIS_WEEK if due < today + timedelta(days=DAYS_PER_WEEK) else LATER


def matching(tasks: list[Row], search: str) -> list[Row]:
    """Tasks whose title contains every word of the search, in any order."""
    words = search.casefold().split()
    return [task for task in tasks if all(word in task["title"].casefold() for word in words)]


def day_summary(dashboard: Row) -> str:
    """e.g. `You have 1 overdue task and 2 tasks due soon.`"""
    overdue, soon = len(dashboard["overdue_tasks"]), len(dashboard["due_soon_tasks"])
    parts = []
    if overdue:
        parts.append(plural(overdue, "overdue task"))
    if soon:
        parts.append(f"{plural(soon, 'task')} due soon")
    return f"You have {' and '.join(parts)}." if parts else "You're on track: nothing is due soon."


def progress_text(metrics: Row) -> str:
    """e.g. `3 of 14 tasks done · 2 overdue`."""
    if not metrics["total"]:
        return "No tasks yet"
    late = f" · :red[{metrics['overdue']} overdue]" if metrics["overdue"] else ""
    return f"{metrics['completed']} of {plural(metrics['total'], 'task')} done{late}"


def priority_name(priority: str) -> str:
    return PRIORITY_NAMES.get(priority, priority)


def priority_text(priority: str) -> str:
    """The priority for a list; only the ones above or below normal are coloured."""
    colour = _PRIORITY_COLOURS.get(priority)
    return f":{colour}[{priority_name(priority)}]" if colour else priority_name(priority)


def task_facts(task: Row, names: Mapping[int, str]) -> str:
    """One line for a task card, e.g. `Urgent · Ravi · due 30 Dec 2026 · overdue`."""
    assignee = task["assignee_id"]
    facts = [
        priority_text(task["priority"]),
        names.get(assignee, FORMER_MEMBER) if assignee else UNASSIGNED,
    ]
    if task["due_date"]:
        facts.append(f"due {day(task['due_date'])}")
    if task["is_overdue"]:
        facts.append(":red[overdue]")
    return " · ".join(facts)


def due_text(due_date: str | None, today: date) -> str:
    """When open work is due; how late it is matters more than the date it was due."""
    due = parse_date(due_date)
    if due is None:
        return ":gray[No due date]"
    if due < today:
        return f":red[{plural((today - due).days, 'day')} late]"
    return f":orange[{friendly_day(due, today)}]" if due == today else friendly_day(due, today)


def task_due_text(task: Row, today: date) -> str:
    """Like `due_text`, but finished work is never late."""
    due = parse_date(task["due_date"])
    if due is not None and task["status"] == STATUS_COMPLETED:
        return f":gray[{friendly_day(due, today)}]"
    return due_text(task["due_date"], today)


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
    ITEM_PROPOSED: "Proposed",
    "CONFIRMED": "Task created",
    "REJECTED": "Rejected",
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
            "Status": status_name(task["status"]),
            "Priority": priority_name(task["priority"]),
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
