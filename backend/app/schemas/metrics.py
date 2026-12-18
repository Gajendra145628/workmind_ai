from datetime import date

from pydantic import BaseModel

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


class Dashboard(BaseModel):
    as_of: date
    open_task_counts: dict[str, int]
    overdue_tasks: list[TaskSummary]
    due_soon_tasks: list[TaskSummary]
    projects: list[ProjectRead]
    recent_work_updates: list[WorkUpdateRead]
