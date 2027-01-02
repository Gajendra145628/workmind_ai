"""Uploaded documents."""

from ui.views.dates import timestamp
from ui.views.text import Row

DOCUMENT_STATUS_BADGES = {
    "READY": ":green-background[Ready]",
    "PROCESSING": ":orange-background[Processing]",
    "FAILED": ":red-background[Failed]",
}
BYTES_PER_KB = 1024


def human_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB"):
        if size < BYTES_PER_KB:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= BYTES_PER_KB
    return f"{size:.1f} GB"


def document_facts(document: Row) -> str:
    """One line under a document's name: why it failed, or its size and upload time."""
    if document["error"]:
        return document["error"]
    return f"{human_size(document['size_bytes'])} · {timestamp(document['created_at'])}"


def any_processing(documents: list[Row]) -> bool:
    return any(document["status"] == "PROCESSING" for document in documents)
