"""Wording shared by every kind of display helper."""

import re
from collections.abc import Mapping
from typing import Any

Row = dict[str, Any]
CODE_SPAN = re.compile(r"(```.*?```|`[^`\n]*`)", re.DOTALL)


def plain_dollars(text: str) -> str:
    """Escape `$` outside code, or Streamlit renders "$5 and $10" as a math formula."""
    parts = CODE_SPAN.split(text)
    return "".join(
        part if CODE_SPAN.fullmatch(part) else part.replace("$", r"\$") for part in parts
    )


def humanize(value: str) -> str:
    """`PROJECT_MANAGER` → `Project manager`."""
    return value.replace("_", " ").capitalize()


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def by_id(items: list[Row]) -> dict[int, Row]:
    """Index rows by `id`, so selectboxes can hold stable ids instead of whole dicts."""
    return {item["id"]: item for item in items}


def changed_fields(original: Mapping[str, Any], edited: Mapping[str, Any]) -> Row:
    """Only the fields the user actually changed, so PATCH requests stay minimal."""
    return {key: value for key, value in edited.items() if original.get(key) != value}
