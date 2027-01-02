"""The assistant's chats, sources and proposed actions."""

from ui.views.text import Row, humanize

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
