"""Projects: status, dates and progress."""

from ui.views.dates import day
from ui.views.text import Row, humanize, plural

_PROJECT_STATUS_COLOURS = {
    "PLANNED": "gray",
    "ACTIVE": "blue",
    "ON_HOLD": "orange",
    "COMPLETED": "green",
}
PROJECT_STATUSES = ["PLANNED", "ACTIVE", "ON_HOLD", "COMPLETED"]
ARCHIVED_PROJECT = "Archived project"


def project_status_pill(status: str) -> str:
    return f":{_PROJECT_STATUS_COLOURS.get(status, 'gray')}-background[{humanize(status)}]"


def project_dates(project: Row) -> str:
    start, target = project["start_date"], project["target_date"]
    if start and target:
        return f"{day(start)} → {day(target)}"
    if target:
        return f"due {day(target)}"
    return f"from {day(start)}" if start else ""


def progress_text(metrics: Row) -> str:
    """e.g. `3 of 14 tasks done · 2 overdue`."""
    if not metrics["total"]:
        return "No tasks yet"
    late = f" · :red[{metrics['overdue']} overdue]" if metrics["overdue"] else ""
    return f"{metrics['completed']} of {plural(metrics['total'], 'task')} done{late}"
