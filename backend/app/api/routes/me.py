from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.metrics import Dashboard
from app.schemas.task import TaskListParams, TaskRead
from app.services.metrics_service import MetricsService
from app.services.task_service import TaskService

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/tasks", response_model=list[TaskRead])
def my_tasks(
    params: Annotated[TaskListParams, Query()], user: CurrentUser, db: DbSession
) -> list[TaskRead]:
    """Tasks assigned to the current user. `assignee_id` in the query is ignored."""
    return [TaskRead.model_validate(t) for t in TaskService(db, user).list_mine(params)]


@router.get("/dashboard", response_model=Dashboard)
def my_dashboard(user: CurrentUser, db: DbSession) -> Dashboard:
    return MetricsService(db, user).dashboard()
