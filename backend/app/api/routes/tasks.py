from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.task import StatusChange, StatusHistoryRead, TaskRead, TaskUpdate
from app.services.task_service import TaskService

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("/{task_id}", response_model=TaskRead)
def get_task(task_id: int, user: CurrentUser, db: DbSession) -> TaskRead:
    return TaskRead.model_validate(TaskService(db, user).get(task_id))


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(task_id: int, changes: TaskUpdate, user: CurrentUser, db: DbSession) -> TaskRead:
    """Project managers only. Send only the fields to change; `assignee_id: null` unassigns."""
    return TaskRead.model_validate(TaskService(db, user).update(task_id, changes))


@router.post("/{task_id}/status", response_model=TaskRead)
def change_task_status(
    task_id: int, change: StatusChange, user: CurrentUser, db: DbSession
) -> TaskRead:
    """Assignee or project manager. BLOCKED requires a note explaining the blocker."""
    return TaskRead.model_validate(TaskService(db, user).change_status(task_id, change))


@router.post("/{task_id}/archive", response_model=TaskRead)
def archive_task(task_id: int, user: CurrentUser, db: DbSession) -> TaskRead:
    return TaskRead.model_validate(TaskService(db, user).archive(task_id))


@router.get("/{task_id}/history", response_model=list[StatusHistoryRead])
def task_status_history(task_id: int, user: CurrentUser, db: DbSession) -> list[StatusHistoryRead]:
    history = TaskService(db, user).status_history(task_id)
    return [StatusHistoryRead.model_validate(h) for h in history]
