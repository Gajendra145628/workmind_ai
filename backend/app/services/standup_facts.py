"""What a stand-up is based on: the user's own activity since the last working day."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core import clock
from app.models.task import Task, TaskStatus, WorkUpdate
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.repositories.task_repository import MAX_PAGE_SIZE, TaskFilter, TaskRepository
from app.repositories.work_update_repository import WorkUpdateFilter, WorkUpdateRepository
from app.schemas.report import StandupFacts, StandupNote, StandupTask
from app.schemas.task import TaskSummary
from app.services.project_service import ProjectService

UP_NEXT_LIMIT = 3
SATURDAY = 5


def last_working_day(today: date) -> date:
    """The weekday before `today`: on a Monday, that is Friday."""
    day = today - timedelta(days=1)
    while day.weekday() >= SATURDAY:
        day -= timedelta(days=1)
    return day


class StandupFactsReader:
    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._tasks = TaskRepository(db)

    def read(self) -> StandupFacts:
        today = clock.today()
        since = clock.start_of(last_working_day(today))
        mine = self._my_tasks()
        ongoing = replace(mine, active_projects_only=True)
        up_next = replace(ongoing, statuses=[TaskStatus.TODO], limit=UP_NEXT_LIMIT)
        updates = WorkUpdateRepository(self._db).search(
            WorkUpdateFilter(user_id=self._actor.id, since=since, project_ids=mine.project_ids)
        )
        return StandupFacts(
            since=since,
            today=today,
            completed=self._described(replace(mine, completed_since=since)),
            work_updates=self._notes(list(reversed(updates))),
            in_progress=self._described(replace(ongoing, statuses=[TaskStatus.IN_PROGRESS])),
            blocked=self._described(replace(ongoing, statuses=[TaskStatus.BLOCKED])),
            up_next=self._described(up_next),
        )

    def _my_tasks(self) -> TaskFilter:
        """Tasks assigned to the actor in projects they still belong to (admins: all)."""
        project_ids = (
            None
            if self._actor.is_admin
            else ProjectRepository(self._db).member_project_ids(self._actor.id)
        )
        return TaskFilter(project_ids=project_ids, assignee_id=self._actor.id, limit=MAX_PAGE_SIZE)

    def _described(self, criteria: TaskFilter) -> list[StandupTask]:
        """Matching tasks with their project's name and the note of their last status change."""
        tasks = self._tasks.search(criteria)
        notes = self._tasks.latest_status_notes([task.id for task in tasks])
        projects = self._project_names()
        return [_describe(task, projects[task.project_id], notes.get(task.id)) for task in tasks]

    def _notes(self, updates: Sequence[WorkUpdate]) -> list[StandupNote]:
        task_ids = [update.task_id for update in updates if update.task_id is not None]
        titles = self._tasks.titles(task_ids)
        projects = self._project_names()
        return [
            StandupNote(
                content=update.content,
                project=projects[update.project_id],
                task_title=titles.get(update.task_id) if update.task_id is not None else None,
            )
            for update in updates
        ]

    def _project_names(self) -> dict[int, str]:
        projects = ProjectService(self._db, self._actor).list_visible(include_archived=True)
        return {project.id: project.name for project in projects}


def _describe(task: Task, project: str, note: str | None) -> StandupTask:
    return StandupTask(
        **TaskSummary.model_validate(task).model_dump(), project=project, status_note=note
    )
