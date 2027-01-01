from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import ColumnElement, Select, and_, func, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.task import Task, TaskPriority, TaskStatus, TaskStatusHistory

DUE_SOON_DAYS = 3
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


@dataclass(frozen=True)
class TaskFilter:
    """Criteria for task searches. `None` means "don't filter on this"."""

    project_ids: Sequence[int] | None = None
    assignee_id: int | None = None
    unassigned_only: bool = False
    statuses: Sequence[TaskStatus] | None = None
    priority: TaskPriority | None = None
    due_before: date | None = None
    due_after: date | None = None
    overdue_as_of: date | None = None
    due_soon_as_of: date | None = None
    completed_since: datetime | None = None
    include_archived: bool = False
    active_projects_only: bool = False
    limit: int = DEFAULT_PAGE_SIZE
    offset: int = 0


def overdue_condition(today: date) -> ColumnElement[bool]:
    return and_(
        Task.due_date < today,
        Task.status != TaskStatus.COMPLETED,
        Task.archived_at.is_(None),
    )


def due_soon_condition(today: date) -> ColumnElement[bool]:
    return and_(
        Task.due_date >= today,
        Task.due_date <= today + timedelta(days=DUE_SOON_DAYS),
        Task.status != TaskStatus.COMPLETED,
        Task.archived_at.is_(None),
    )


class TaskRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find(self, task_id: int) -> Task | None:
        return self._db.get(Task, task_id)

    def search(self, criteria: TaskFilter) -> list[Task]:
        query = _apply_filter(select(Task), criteria)
        query = query.order_by(Task.due_date.asc().nulls_last(), Task.id)
        return list(self._db.scalars(query.limit(criteria.limit).offset(criteria.offset)))

    def count(self, criteria: TaskFilter) -> int:
        query = _apply_filter(select(func.count()).select_from(Task), criteria)
        return self._db.scalar(query) or 0

    def count_by_assignee(self, criteria: TaskFilter) -> dict[int, int]:
        """Matching tasks per assignee id; people without any are left out."""
        query = _apply_filter(select(Task.assignee_id, func.count()), criteria)
        query = query.where(Task.assignee_id.is_not(None)).group_by(Task.assignee_id)
        return {user_id: total for user_id, total in self._db.execute(query).tuples()}

    def count_by_status(self, project_id: int) -> dict[TaskStatus, int]:
        query = (
            select(Task.status, func.count())
            .where(Task.project_id == project_id, Task.archived_at.is_(None))
            .group_by(Task.status)
        )
        counts = {status: 0 for status in TaskStatus}
        counts.update({status: total for status, total in self._db.execute(query).tuples()})
        return counts

    def count_open_assigned(self, project_id: int, user_id: int) -> int:
        open_statuses = [s for s in TaskStatus if s != TaskStatus.COMPLETED]
        return self.count(
            TaskFilter(project_ids=[project_id], assignee_id=user_id, statuses=open_statuses)
        )

    def titles(self, task_ids: Sequence[int]) -> dict[int, str]:
        query = select(Task.id, Task.title).where(Task.id.in_(task_ids))
        return {task_id: title for task_id, title in self._db.execute(query).tuples()}

    def latest_status_notes(self, task_ids: Sequence[int]) -> dict[int, str]:
        """The note of each task's most recent status change, such as why it is blocked."""
        query = (
            select(TaskStatusHistory.task_id, TaskStatusHistory.note)
            .where(TaskStatusHistory.task_id.in_(task_ids))
            .distinct(TaskStatusHistory.task_id)
            .order_by(
                TaskStatusHistory.task_id,
                TaskStatusHistory.changed_at.desc(),
                TaskStatusHistory.id.desc(),
            )
        )
        return {task_id: note for task_id, note in self._db.execute(query).tuples() if note}

    def status_history(self, task_id: int) -> list[TaskStatusHistory]:
        query = (
            select(TaskStatusHistory)
            .where(TaskStatusHistory.task_id == task_id)
            .order_by(TaskStatusHistory.changed_at, TaskStatusHistory.id)
        )
        return list(self._db.scalars(query))


def _apply_filter(query: Select, criteria: TaskFilter) -> Select:
    conditions = _membership_conditions(criteria) + _date_conditions(criteria)
    if not criteria.include_archived:
        conditions.append(Task.archived_at.is_(None))
    return query.where(*conditions)


def _membership_conditions(criteria: TaskFilter) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if criteria.project_ids is not None:
        conditions.append(Task.project_id.in_(criteria.project_ids))
    if criteria.active_projects_only:
        active = select(Project.id).where(Project.archived_at.is_(None))
        conditions.append(Task.project_id.in_(active))
    if criteria.assignee_id is not None:
        conditions.append(Task.assignee_id == criteria.assignee_id)
    if criteria.unassigned_only:
        conditions.append(Task.assignee_id.is_(None))
    if criteria.statuses is not None:
        conditions.append(Task.status.in_(criteria.statuses))
    if criteria.priority is not None:
        conditions.append(Task.priority == criteria.priority)
    return conditions


def _date_conditions(criteria: TaskFilter) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if criteria.due_before is not None:
        conditions.append(Task.due_date <= criteria.due_before)
    if criteria.due_after is not None:
        conditions.append(Task.due_date >= criteria.due_after)
    if criteria.overdue_as_of is not None:
        conditions.append(overdue_condition(criteria.overdue_as_of))
    if criteria.due_soon_as_of is not None:
        conditions.append(due_soon_condition(criteria.due_soon_as_of))
    if criteria.completed_since is not None:
        conditions.append(Task.completed_at >= criteria.completed_since)
    return conditions
