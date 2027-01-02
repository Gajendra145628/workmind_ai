"""Meetings and their action items."""

from collections.abc import Mapping

from ui.views.dates import timestamp
from ui.views.tasks import UNASSIGNED
from ui.views.text import Row, humanize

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
