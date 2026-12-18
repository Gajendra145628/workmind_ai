import enum
from datetime import date
from typing import Any

FieldDiff = dict[str, dict[str, Any]]


def apply_changes(entity: object, values: dict[str, Any]) -> FieldDiff:
    """Set each changed attribute on `entity` and return {field: {"from": old, "to": new}}.

    Unchanged values are skipped, so an empty result means nothing needs saving or auditing.
    The diff is JSON-friendly so it can be stored directly in the audit log.
    """
    diff: FieldDiff = {}
    for field, new_value in values.items():
        old_value = getattr(entity, field)
        if old_value == new_value:
            continue
        setattr(entity, field, new_value)
        diff[field] = {"from": _to_json(old_value), "to": _to_json(new_value)}
    return diff


def _to_json(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, date):
        return value.isoformat()
    return value
