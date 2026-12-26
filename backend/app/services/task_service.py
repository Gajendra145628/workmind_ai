"""Task lifecycle rules.

Who can do what (admins count as managers of every project):
- Any project member can view the project's tasks and create tasks; employees may only
  assign a new task to themselves (or leave it unassigned).
- Only managers can edit task fields (title, description, priority, due date, assignee)
  or archive a task.
- The assignee or a manager can change status and post progress updates.
- Archived tasks, and all tasks in archived projects, are read-only.
"""

from dataclasses import replace
from datetime import date

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.models.task import Task, TaskStatus, TaskStatusHistory
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.repositories.task_repository import TaskFilter, TaskRepository
from app.schemas.task import StatusChange, TaskCreate, TaskListParams, TaskUpdate
from app.services import audit_service
from app.services.changes import apply_changes
from app.services.project_access import ProjectAccess, ensure_not_archived


class TaskService:
    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._access = ProjectAccess(db, actor)
        self._projects = ProjectRepository(db)
        self._tasks = TaskRepository(db)

    # --- commands -------------------------------------------------------------------------------

    def create(self, project_id: int, data: TaskCreate) -> Task:
        task = self.stage(project_id, data)
        self._db.commit()
        return task

    def stage(self, project_id: int, data: TaskCreate) -> Task:
        """Validate and add a task without committing, so callers can create several at once."""
        ensure_not_archived(self._access.viewable_project(project_id))
        self._ensure_assignable(project_id, data.assignee_id)
        _ensure_not_in_past(data.due_date)
        task = Task(
            project_id=project_id,
            created_by=self._actor.id,
            status=TaskStatus.TODO,
            **data.model_dump(),
        )
        self._db.add(task)
        self._db.flush()
        self._record_status(task, from_status=None, note=None)
        self._audit("task.created", task, {"title": task.title, "assignee_id": task.assignee_id})
        return task

    def update(self, task_id: int, changes: TaskUpdate) -> Task:
        task = self._task_for_manager_write(task_id)
        values = changes.changes()
        if "assignee_id" in values:
            self._ensure_assignable(task.project_id, values["assignee_id"])
        if values.get("due_date") not in (None, task.due_date):
            _ensure_not_in_past(values["due_date"])
        diff = apply_changes(task, values)
        if diff:
            self._audit("task.updated", task, diff)
            self._db.commit()
        return task

    def change_status(self, task_id: int, change: StatusChange) -> Task:
        task = self.check_status_change(task_id, change)
        previous = task.status
        task.transition_to(change.status)
        self._record_status(task, from_status=previous, note=change.note)
        self._audit(
            "task.status_changed",
            task,
            {"from": previous.value, "to": change.status.value, "note": change.note},
        )
        self._db.commit()
        return task

    def archive(self, task_id: int) -> Task:
        task = self._task_for_manager_write(task_id)
        task.archived_at = clock.now()
        self._audit("task.archived", task, {})
        self._db.commit()
        return task

    # --- queries --------------------------------------------------------------------------------

    def get(self, task_id: int) -> Task:
        task = self._tasks.find(task_id)
        if task is None or not self._can_view_project(task.project_id):
            raise NotFoundError(f"Task {task_id} not found")
        return task

    def get_for_progress_update(self, task_id: int) -> Task:
        """The task, if the actor may change its status or report progress on it."""
        task = self.get(task_id)
        if task.assignee_id != self._actor.id and not self._access.is_manager(task.project_id):
            raise PermissionDeniedError(
                "Only the assignee or a project manager can update this task"
            )
        self._ensure_writable(task)
        return task

    def check_status_change(self, task_id: int, change: StatusChange) -> Task:
        """The task, if the actor may apply `change` to it now; raises the reason otherwise."""
        task = self.get_for_progress_update(task_id)
        if task.status == change.status:
            raise ConflictError(f"Task is already {change.status.value}")
        if not task.can_transition_to(change.status):
            raise ConflictError(
                f"Cannot move a task from {task.status.value} to {change.status.value}"
            )
        return task

    def status_history(self, task_id: int) -> list[TaskStatusHistory]:
        return self._tasks.status_history(self.get(task_id).id)

    def list_for_project(self, project_id: int, params: TaskListParams) -> list[Task]:
        self._access.viewable_project(project_id)
        return self._tasks.search(
            to_task_filter(params, project_ids=[project_id], assignee_id=params.assignee_id)
        )

    def list_mine(self, params: TaskListParams) -> list[Task]:
        project_ids = (
            None if self._actor.is_admin else self._projects.member_project_ids(self._actor.id)
        )
        mine = to_task_filter(params, project_ids=project_ids, assignee_id=self._actor.id)
        return self._tasks.search(replace(mine, active_projects_only=not params.include_archived))

    # --- helpers --------------------------------------------------------------------------------

    def _task_for_manager_write(self, task_id: int) -> Task:
        task = self.get(task_id)
        if not self._access.is_manager(task.project_id):
            raise PermissionDeniedError("Only project managers can do this")
        self._ensure_writable(task)
        return task

    def _ensure_writable(self, task: Task) -> None:
        if task.is_archived:
            raise BusinessRuleError(f"Task {task.id} is archived and read-only")
        project = self._projects.find(task.project_id)
        if project is not None:
            ensure_not_archived(project)

    def _ensure_assignable(self, project_id: int, assignee_id: int | None) -> None:
        if assignee_id is None:
            return
        if assignee_id != self._actor.id and not self._access.is_manager(project_id):
            raise PermissionDeniedError("Employees can only assign tasks to themselves")
        membership = self._projects.find_membership(project_id, assignee_id)
        if membership is None or not membership.user.is_active:
            raise BusinessRuleError("Assignee must be an active member of the project")

    def _can_view_project(self, project_id: int) -> bool:
        try:
            self._access.viewable_project(project_id)
        except NotFoundError:
            return False
        return True

    def _record_status(
        self, task: Task, *, from_status: TaskStatus | None, note: str | None
    ) -> None:
        self._db.add(
            TaskStatusHistory(
                task_id=task.id,
                from_status=from_status,
                to_status=task.status,
                changed_by=self._actor.id,
                note=note,
            )
        )

    def _audit(self, action: str, task: Task, details: dict) -> None:
        audit_service.record(
            self._db,
            actor_id=self._actor.id,
            action=action,
            entity_type="task",
            entity_id=task.id,
            details={"project_id": task.project_id, **details},
        )


def to_task_filter(
    params: TaskListParams, *, project_ids: list[int] | None, assignee_id: int | None
) -> TaskFilter:
    return TaskFilter(
        project_ids=project_ids,
        assignee_id=assignee_id,
        statuses=params.status,
        priority=params.priority,
        due_before=params.due_before,
        due_after=params.due_after,
        overdue_as_of=clock.today() if params.overdue else None,
        include_archived=params.include_archived,
        limit=params.limit,
        offset=params.offset,
    )


def _ensure_not_in_past(due_date: date | None) -> None:
    if due_date is not None and due_date < clock.today():
        raise BusinessRuleError("due_date cannot be in the past")
