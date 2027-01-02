"""Tasks: status, priority, due dates, grouping and search."""

from collections.abc import Mapping
from datetime import date, timedelta

from ui.views.dates import DAYS_PER_WEEK, day, friendly_day, parse_date, timestamp
from ui.views.text import Row, humanize, plural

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
# Mirrors the backend's task rules so the UI only offers moves the API will accept.
ALLOWED_TRANSITIONS = {
    "TODO": ["IN_PROGRESS", "BLOCKED"],
    "IN_PROGRESS": ["COMPLETED", "BLOCKED", "TODO"],
    "BLOCKED": ["IN_PROGRESS", "TODO"],
    "COMPLETED": ["IN_PROGRESS"],
}
UNASSIGNED = "Unassigned"
FORMER_MEMBER = "Former member"
OVERDUE = "Overdue"
THIS_WEEK = "Next 7 days"
LATER = "Later"
NO_DUE_DATE = "No due date"
FINISHED = "Completed"


def status_name(status: str) -> str:
    """`IN_PROGRESS` → `In progress`."""
    return TASK_STATUS_NAMES.get(status, humanize(status))


def status_pill(status: str) -> str:
    return f":{_STATUS_COLOURS.get(status, 'gray')}-background[{status_name(status)}]"


def by_status(tasks: list[Row]) -> dict[str, list[Row]]:
    """Tasks grouped into board columns; every status has a column, even an empty one."""
    return {
        status: [task for task in tasks if task["status"] == status] for status in TASK_STATUS_NAMES
    }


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
