from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.models.task import WorkUpdate
from app.models.user import User
from app.repositories.work_update_repository import WorkUpdateFilter, WorkUpdateRepository
from app.schemas.task import WorkUpdateCreate
from app.services.project_access import ProjectAccess, ensure_not_archived
from app.services.task_service import TaskService


class WorkUpdateService:
    """Progress notes. Project-level notes: any member. Task notes: assignee or manager."""

    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._access = ProjectAccess(db, actor)
        self._updates = WorkUpdateRepository(db)

    def add(self, project_id: int, data: WorkUpdateCreate) -> WorkUpdate:
        ensure_not_archived(self._access.viewable_project(project_id))
        if data.task_id is not None:
            self._ensure_can_report_on_task(project_id, data.task_id)
        update = WorkUpdate(
            project_id=project_id,
            task_id=data.task_id,
            user_id=self._actor.id,
            content=data.content,
        )
        self._db.add(update)
        self._db.commit()
        return update

    def list_for_project(
        self, project_id: int, *, user_id: int | None, since: datetime | None, limit: int
    ) -> list[WorkUpdate]:
        self._access.viewable_project(project_id)
        return self._updates.search(
            WorkUpdateFilter(project_ids=[project_id], user_id=user_id, since=since, limit=limit)
        )

    def _ensure_can_report_on_task(self, project_id: int, task_id: int) -> None:
        task = TaskService(self._db, self._actor).get_for_progress_update(task_id)
        if task.project_id != project_id:
            raise BusinessRuleError(f"Task {task_id} does not belong to project {project_id}")
