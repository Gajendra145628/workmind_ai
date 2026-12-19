"""Small display helpers shared by pages. Pure functions, so they're easy to test."""

from typing import Any

STATUS_BADGES = {"READY": "🟢 Ready", "PROCESSING": "🟡 Processing", "FAILED": "🔴 Failed"}
BYTES_PER_KB = 1024


def human_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB"):
        if size < BYTES_PER_KB:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= BYTES_PER_KB
    return f"{size:.1f} GB"


def document_rows(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Documents shaped for a table: readable status, size and upload time."""
    return [
        {
            "Name": document["filename"],
            "Status": STATUS_BADGES.get(document["status"], document["status"]),
            "Chunks": document["chunk_count"],
            "Size": human_size(document["size_bytes"]),
            "Uploaded": document["created_at"][:16].replace("T", " "),
            "Problem": document["error"] or "",
        }
        for document in documents
    ]


def any_processing(documents: list[dict[str, Any]]) -> bool:
    return any(document["status"] == "PROCESSING" for document in documents)


def source_label(source: dict[str, Any]) -> str:
    """e.g. `[2] handbook.pdf · page 3`, or `[1] notes.md · Deployment`."""
    location = f"page {source['page']}" if source["page"] is not None else source["section"]
    label = f"[{source['number']}] {source['document_name']}"
    return f"{label} · {location}" if location else label
