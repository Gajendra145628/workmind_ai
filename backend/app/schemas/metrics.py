from datetime import date

from pydantic import BaseModel

from app.models.user import Role
from app.schemas.project import ProjectRead
from app.schemas.task import TaskSummary, WorkUpdateRead


class ProjectMetrics(BaseModel):
    """Numbers computed in SQL. Archived tasks are excluded everywhere."""

    project_id: int
    as_of: date
    total: int
    todo: int
    in_progress: int
    blocked: int
    completed: int
    overdue: int
    due_soon: int
    completion_pct: float
    blocked_tasks: list[TaskSummary]
    overdue_tasks: list[TaskSummary]
    due_soon_tasks: list[TaskSummary]


class PersonWorkload(BaseModel):
    """One person's projects and task counts. Archived projects and tasks are excluded."""

    user_id: int
    name: str
    role: Role
    is_active: bool
    projects: list[str]
    open_tasks: int
    blocked_tasks: int
    overdue_tasks: int
    completed_tasks: int


class OpenWork(BaseModel):
    """What someone would leave behind in active projects if their account were deactivated."""

    open_tasks: int
    only_manager_of: list[str]


class Dashboard(BaseModel):
    as_of: date
    open_task_counts: dict[str, int]
    overdue_tasks: list[TaskSummary]
    due_soon_tasks: list[TaskSummary]
    projects: list[ProjectRead]
    recent_work_updates: list[WorkUpdateRead]
