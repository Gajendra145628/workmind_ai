"""The whole company's people and tasks, for admins only.

Everyone else sees tasks one project at a time, through `TaskService` and `ProjectAccess`.
Archived tasks and the tasks of archived projects are left out.
"""

from dataclasses import replace

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import PermissionDeniedError
from app.models.task import Task, TaskStatus
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.repositories.task_repository import TaskFilter, TaskRepository
from app.repositories.user_repository import UserRepository
from app.schemas.metrics import OpenWork, PersonWorkload
from app.services import user_service
from app.services.metrics_service import OPEN_STATUSES

ACTIVE_TASKS = TaskFilter(active_projects_only=True)


class CompanyService:
    def __init__(self, db: Session, actor: User) -> None:
        if not actor.is_admin:
            raise PermissionDeniedError("Only admins can see everyone's tasks")
        self._db = db
        self._tasks = TaskRepository(db)
        self._users = UserRepository(db)
        self._projects = ProjectRepository(db)

    def workloads(self) -> list[PersonWorkload]:
        """Every account with its active projects and exact task counts."""
        projects = self._projects.active_names_by_member()
        count = self._tasks.count_by_assignee
        open_tasks = count(replace(ACTIVE_TASKS, statuses=OPEN_STATUSES))
        blocked = count(replace(ACTIVE_TASKS, statuses=[TaskStatus.BLOCKED]))
        overdue = count(replace(ACTIVE_TASKS, overdue_as_of=clock.today()))
        completed = count(replace(ACTIVE_TASKS, statuses=[TaskStatus.COMPLETED]))
        return [
            PersonWorkload(
                user_id=user.id,
                name=user.full_name,
                role=user.role,
                is_active=user.is_active,
                projects=projects.get(user.id, []),
                open_tasks=open_tasks.get(user.id, 0),
                blocked_tasks=blocked.get(user.id, 0),
                overdue_tasks=overdue.get(user.id, 0),
                completed_tasks=completed.get(user.id, 0),
            )
            for user in self._users.list_all()
        ]

    def open_work(self, user_id: int) -> OpenWork:
        """What to hand over before this person's account is deactivated."""
        user = user_service.get_by_id(self._db, user_id)
        theirs = replace(ACTIVE_TASKS, assignee_id=user.id, statuses=OPEN_STATUSES)
        return OpenWork(
            open_tasks=self._tasks.count(theirs),
            only_manager_of=self._projects.names_managed_only_by(user.id),
        )

    def find_tasks(self, criteria: TaskFilter) -> tuple[list[Task], int]:
        """One page of matching tasks, and how many match in total."""
        active_only = replace(criteria, active_projects_only=True)
        return self._tasks.search(active_only), self._tasks.count(active_only)
