"""Task metrics and the personal dashboard.

All numbers come from SQL; nothing here is estimated. Archived tasks are excluded.
Completion % = completed / total * 100, rounded to 1 decimal; 0.0 when there are no tasks.
"""

from dataclasses import replace
from datetime import date

from sqlalchemy.orm import Session

from app.core import clock
from app.models.task import TaskStatus
from app.models.user import User
from app.repositories.task_repository import MAX_PAGE_SIZE, TaskFilter, TaskRepository
from app.repositories.work_update_repository import WorkUpdateFilter, WorkUpdateRepository
from app.schemas.metrics import Dashboard, ProjectMetrics
from app.schemas.project import ProjectRead
from app.schemas.task import TaskSummary, WorkUpdateRead
from app.services.project_access import ProjectAccess
from app.services.project_service import ProjectService

OPEN_STATUSES = (TaskStatus.TODO, TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED)
RECENT_UPDATES_LIMIT = 10


def completion_percentage(completed: int, total: int) -> float:
    if total == 0:
        return 0.0
    return round(completed / total * 100, 1)


class MetricsService:
    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._tasks = TaskRepository(db)

    def project_metrics(self, project_id: int) -> ProjectMetrics:
        ProjectAccess(self._db, self._actor).viewable_project(project_id)
        today = clock.today()
        counts = self._tasks.count_by_status(project_id)
        total = sum(counts.values())
        in_project = TaskFilter(project_ids=[project_id], limit=MAX_PAGE_SIZE)
        return ProjectMetrics(
            project_id=project_id,
            as_of=today,
            total=total,
            todo=counts[TaskStatus.TODO],
            in_progress=counts[TaskStatus.IN_PROGRESS],
            blocked=counts[TaskStatus.BLOCKED],
            completed=counts[TaskStatus.COMPLETED],
            overdue=self._tasks.count(_overdue(in_project, today)),
            due_soon=self._tasks.count(_due_soon(in_project, today)),
            completion_pct=completion_percentage(counts[TaskStatus.COMPLETED], total),
            blocked_tasks=self._summaries(_with_statuses(in_project, [TaskStatus.BLOCKED])),
            overdue_tasks=self._summaries(_overdue(in_project, today)),
            due_soon_tasks=self._summaries(_due_soon(in_project, today)),
        )

    def dashboard(self) -> Dashboard:
        today = clock.today()
        mine = TaskFilter(
            assignee_id=self._actor.id, active_projects_only=True, limit=MAX_PAGE_SIZE
        )
        projects = ProjectService(self._db, self._actor).list_visible()
        updates = WorkUpdateRepository(self._db).search(
            WorkUpdateFilter(user_id=self._actor.id, limit=RECENT_UPDATES_LIMIT)
        )
        return Dashboard(
            as_of=today,
            open_task_counts={
                status.value: self._tasks.count(_with_statuses(mine, [status]))
                for status in OPEN_STATUSES
            },
            overdue_tasks=self._summaries(_overdue(mine, today)),
            due_soon_tasks=self._summaries(_due_soon(mine, today)),
            projects=[ProjectRead.model_validate(p) for p in projects],
            recent_work_updates=[WorkUpdateRead.model_validate(u) for u in updates],
        )

    def _summaries(self, criteria: TaskFilter) -> list[TaskSummary]:
        return [TaskSummary.model_validate(task) for task in self._tasks.search(criteria)]


def _overdue(base: TaskFilter, today: date) -> TaskFilter:
    return replace(base, overdue_as_of=today)


def _due_soon(base: TaskFilter, today: date) -> TaskFilter:
    return replace(base, due_soon_as_of=today)


def _with_statuses(base: TaskFilter, statuses: list[TaskStatus]) -> TaskFilter:
    return replace(base, statuses=statuses)
