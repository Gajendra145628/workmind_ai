from datetime import date, timedelta
from itertools import product

import pytest
from freezegun import freeze_time
from pydantic import ValidationError

from app.core.errors import ConflictError
from app.models.task import ALLOWED_TRANSITIONS, Task, TaskPriority, TaskStatus
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.schemas.task import StatusChange, TaskUpdate
from app.services.changes import apply_changes
from app.services.metrics_service import completion_percentage

TODAY = date(2030, 1, 15)

EXPECTED_ALLOWED = {
    (TaskStatus.TODO, TaskStatus.IN_PROGRESS),
    (TaskStatus.TODO, TaskStatus.BLOCKED),
    (TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED),
    (TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED),
    (TaskStatus.IN_PROGRESS, TaskStatus.TODO),
    (TaskStatus.BLOCKED, TaskStatus.IN_PROGRESS),
    (TaskStatus.BLOCKED, TaskStatus.TODO),
    (TaskStatus.COMPLETED, TaskStatus.IN_PROGRESS),
}


def _task(**fields: object) -> Task:
    defaults: dict[str, object] = {"status": TaskStatus.TODO, "due_date": None, "archived_at": None}
    return Task(**{**defaults, **fields})


# --- status transitions -------------------------------------------------------------------------


@pytest.mark.parametrize(("current", "target"), list(product(TaskStatus, TaskStatus)))
def test_transition_table(current: TaskStatus, target: TaskStatus) -> None:
    """Every one of the 16 pairs is checked, so an accidental edit to the table fails here."""
    assert _task(status=current).can_transition_to(target) == (
        (current, target) in EXPECTED_ALLOWED
    )


def test_transition_table_covers_every_status() -> None:
    assert set(ALLOWED_TRANSITIONS) == set(TaskStatus)


def test_completing_sets_completed_at_and_reopening_clears_it() -> None:
    task = _task(status=TaskStatus.IN_PROGRESS)
    task.transition_to(TaskStatus.COMPLETED)
    assert task.completed_at is not None
    task.transition_to(TaskStatus.IN_PROGRESS)
    assert task.completed_at is None


# --- overdue ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"due_date": TODAY - timedelta(days=1)}, True),
        ({"due_date": TODAY - timedelta(days=1), "status": TaskStatus.BLOCKED}, True),
        ({"due_date": TODAY}, False),  # due today is not yet overdue
        ({"due_date": TODAY + timedelta(days=1)}, False),
        ({"due_date": None}, False),
        ({"due_date": TODAY - timedelta(days=1), "status": TaskStatus.COMPLETED}, False),
        ({"due_date": TODAY - timedelta(days=1), "archived_at": TODAY}, False),
    ],
)
def test_is_overdue(fields: dict, expected: bool) -> None:
    with freeze_time(TODAY):
        assert _task(**fields).is_overdue is expected


# --- completion percentage ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("completed", "total", "expected"),
    [(0, 0, 0.0), (0, 5, 0.0), (5, 5, 100.0), (1, 3, 33.3), (2, 3, 66.7)],
)
def test_completion_percentage(completed: int, total: int, expected: float) -> None:
    assert completion_percentage(completed, total) == expected


# --- schemas ------------------------------------------------------------------------------------


def test_blocked_status_requires_a_note() -> None:
    with pytest.raises(ValidationError):
        StatusChange(status=TaskStatus.BLOCKED)
    with pytest.raises(ValidationError):
        StatusChange(status=TaskStatus.BLOCKED, note="   ")
    assert StatusChange(status=TaskStatus.BLOCKED, note="Waiting on API keys").note


def test_patch_rejects_null_for_required_fields_but_allows_nullable_ones() -> None:
    with pytest.raises(ValidationError):
        TaskUpdate(title=None)
    with pytest.raises(ValidationError):
        ProjectUpdate(name=None)
    assert TaskUpdate(assignee_id=None).changes() == {"assignee_id": None}
    assert TaskUpdate().changes() == {}


def test_project_dates_must_be_ordered() -> None:
    with pytest.raises(ValidationError):
        ProjectCreate(name="X", start_date=date(2030, 2, 1), target_date=date(2030, 1, 1))


# --- change tracking ----------------------------------------------------------------------------


def test_apply_changes_returns_json_friendly_diff_and_skips_unchanged() -> None:
    task = _task(priority=TaskPriority.LOW, title="Same", due_date=date(2030, 1, 1))
    diff = apply_changes(
        task, {"priority": TaskPriority.HIGH, "title": "Same", "due_date": date(2030, 2, 1)}
    )
    assert diff == {
        "priority": {"from": "LOW", "to": "HIGH"},
        "due_date": {"from": "2030-01-01", "to": "2030-02-01"},
    }
    assert task.priority == TaskPriority.HIGH


def test_a_forbidden_transition_is_refused_by_the_task_itself() -> None:
    task = _task(status=TaskStatus.TODO)
    with pytest.raises(ConflictError, match="Cannot move a task from TODO to COMPLETED"):
        task.transition_to(TaskStatus.COMPLETED)
    assert task.status == TaskStatus.TODO
    assert task.completed_at is None
