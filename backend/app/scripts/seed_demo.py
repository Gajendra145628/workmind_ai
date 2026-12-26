"""Add sample projects, tasks, documents and a meeting to try the app with, or remove them.

Needs an admin account (see `create_admin`). An existing project manager and employee play the
lead and the developer; the other people get new accounts. Existing projects are not changed.

Usage (from the repo root):
    PYTHONPATH=backend python -m app.scripts.seed_demo
    PYTHONPATH=backend python -m app.scripts.seed_demo --remove
New accounts use WORKMIND_DEMO_PASSWORD, or a random password that is printed once.
"""

import argparse
import os
import secrets
import sys
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm import FakeLLM
from app.core import clock
from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.session import get_sessionmaker
from app.kb.runtime import KnowledgeBase, get_knowledge_base
from app.models.project import Project, ProjectRole
from app.models.task import Task, TaskStatus
from app.models.user import Role, User
from app.schemas.meeting import ExtractedActionItem, MeetingAnalysis, MeetingCreate
from app.schemas.project import MemberAdd, ProjectCreate
from app.schemas.task import StatusChange, TaskCreate, WorkUpdateCreate
from app.schemas.user import UserCreate
from app.scripts.demo_data import (
    PROJECTS,
    MeetingPlan,
    Part,
    ProjectPlan,
    TaskPlan,
    UpdatePlan,
)
from app.services import user_service
from app.services.document_service import DocumentService
from app.services.ingestion_service import IngestionService
from app.services.meeting_service import MeetingService
from app.services.project_service import ProjectService
from app.services.task_service import TaskService
from app.services.work_update_service import WorkUpdateService

Cast = dict[Part, User]

SAMPLE_MARK = "(Sample data)"  # ends every sample project's description; `remove` looks for it
DEMO_ACCOUNTS = {
    Part.LEAD: ("Meera Nair", "meera.demo@example.com", Role.PROJECT_MANAGER),
    Part.DEVELOPER: ("Kabir Rao", "kabir.demo@example.com", Role.EMPLOYEE),
    Part.DESIGNER: ("Sana Iyer", "sana.demo@example.com", Role.EMPLOYEE),
    Part.TESTER: ("Arjun Das", "arjun.demo@example.com", Role.EMPLOYEE),
}
DEMO_EMAILS = frozenset(email for _, email, _ in DEMO_ACCOUNTS.values())
STEPS_TO = {
    TaskStatus.TODO: (),
    TaskStatus.IN_PROGRESS: (TaskStatus.IN_PROGRESS,),
    TaskStatus.BLOCKED: (TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED),
    TaskStatus.COMPLETED: (TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED),
}
HISTORY_DAYS_AGO = (14, 5, 1)  # created, started, finished or blocked


# --- people -------------------------------------------------------------------------------------


def find_admin(db: Session) -> User:
    admin = _first_with_role(db, Role.ADMIN)
    if admin is None:
        raise NotFoundError("Create an admin account first (app.scripts.create_admin)")
    return admin


def choose_cast(db: Session, password: str) -> Cast:
    """Existing people play the lead and the developer, so their own logins show real content."""
    cast = {
        Part.ADMIN: find_admin(db),
        Part.LEAD: _first_with_role(db, Role.PROJECT_MANAGER),
        Part.DEVELOPER: _first_with_role(db, Role.EMPLOYEE),
    }
    for part in DEMO_ACCOUNTS:
        if cast.get(part) is None:
            cast[part] = _demo_account(db, part, password)
    return cast


def _first_with_role(db: Session, role: Role) -> User | None:
    people = [user for user in user_service.list_active_users(db) if user.role == role]
    return min(people, key=lambda user: user.id, default=None)


def _demo_account(db: Session, part: Part, password: str) -> User:
    full_name, email, role = DEMO_ACCOUNTS[part]
    data = UserCreate(email=email, full_name=full_name, password=password)
    return user_service.register(db, data, role=role)


# --- adding -------------------------------------------------------------------------------------


def seed(db: Session, kb: KnowledgeBase, password: str) -> Cast:
    if sample_projects(db):
        raise ConflictError("The sample data is already there; run with --remove first")
    cast = choose_cast(db, password)
    for plan in PROJECTS:
        ProjectSeeder(db, kb, cast).add(plan)
    return cast


def sample_projects(db: Session) -> list[Project]:
    return list(db.scalars(select(Project).where(Project.description.endswith(SAMPLE_MARK))))


class ProjectSeeder:
    """Creates planned projects through the services, so the usual rules and audit log apply."""

    def __init__(self, db: Session, kb: KnowledgeBase, cast: Cast) -> None:
        self._db = db
        self._kb = kb
        self._cast = cast
        self._admin = cast[Part.ADMIN]

    def add(self, plan: ProjectPlan) -> None:
        project_id = self._create_project(plan)
        for task in plan.tasks:
            self._add_task(project_id, task)
        for update in plan.updates:
            self._add_update(project_id, update)
        for meeting in plan.meetings:
            self._add_meeting(project_id, meeting)
        for filename, text in plan.documents:
            self._add_document(project_id, filename, text)
        self._db.commit()

    def _create_project(self, plan: ProjectPlan) -> int:
        service = ProjectService(self._db, self._admin)
        data = ProjectCreate(
            name=plan.name,
            description=f"{plan.description} {SAMPLE_MARK}",
            start_date=_day(plan.starts_in_days),
            target_date=_day(plan.ends_in_days),
            status=plan.status,
        )
        project = service.create(data)
        for part in plan.members:
            role = ProjectRole.MANAGER if part == Part.LEAD else ProjectRole.MEMBER
            service.add_member(
                project.id, MemberAdd(user_id=self._cast[part].id, project_role=role)
            )
        return project.id

    def _add_task(self, project_id: int, plan: TaskPlan) -> None:
        data = TaskCreate(
            title=plan.title,
            priority=plan.priority,
            assignee_id=self._cast[plan.assignee].id if plan.assignee else None,
        )
        task = TaskService(self._db, self._cast[Part.LEAD]).create(project_id, data)
        # Set directly: the service rightly refuses due dates in the past.
        task.due_date = None if plan.due_in_days is None else _day(plan.due_in_days)
        self._move_along(task, plan)
        self._backdate(task)

    def _move_along(self, task: Task, plan: TaskPlan) -> None:
        worker = self._cast[plan.assignee or Part.LEAD]
        for status in STEPS_TO[plan.status]:
            note = plan.note if status == plan.status else None
            change = StatusChange(status=status, note=note)
            TaskService(self._db, worker).change_status(task.id, change)

    def _backdate(self, task: Task) -> None:
        """Spread the history over the last days; otherwise everything happened this second."""
        history = TaskService(self._db, self._admin).status_history(task.id)
        for entry, days_ago in zip(history, HISTORY_DAYS_AGO, strict=False):
            entry.changed_at = _moment(days_ago)
        task.created_at = _moment(HISTORY_DAYS_AGO[0])
        if task.completed_at is not None:
            task.completed_at = history[-1].changed_at

    def _add_update(self, project_id: int, plan: UpdatePlan) -> None:
        service = WorkUpdateService(self._db, self._cast[plan.author])
        update = service.add(project_id, WorkUpdateCreate(content=plan.content))
        update.created_at = _moment(plan.days_ago)

    def _add_meeting(self, project_id: int, plan: MeetingPlan) -> None:
        # The analysis is prepared, so seeding needs no Gemini key and always gives the same result.
        prepared = FakeLLM(responses=[self._analysis(plan).model_dump_json()])
        notes = self._with_names(plan.notes)
        MeetingService(self._db, self._cast[Part.LEAD], prepared).submit(
            project_id, MeetingCreate(title=plan.title, notes=notes)
        )

    def _analysis(self, plan: MeetingPlan) -> MeetingAnalysis:
        items = [
            ExtractedActionItem(
                title=item.title,
                owner=self._cast[item.owner].full_name,
                due_date=None if item.due_in_days is None else _day(item.due_in_days),
                evidence=self._with_names(item.evidence),
            )
            for item in plan.action_items
        ]
        return MeetingAnalysis(
            summary=plan.summary,
            decisions=list(plan.decisions),
            risks=list(plan.risks),
            open_questions=list(plan.open_questions),
            action_items=items,
        )

    def _with_names(self, text: str) -> str:
        first_names = {part.value: user.full_name.split()[0] for part, user in self._cast.items()}
        return text.format(**first_names)

    def _add_document(self, project_id: int, filename: str, text: str) -> None:
        service = DocumentService(self._db, self._admin, self._kb)
        document = service.upload(project_id, filename, text.encode("utf-8"))
        IngestionService(self._db, self._kb).ingest(document.id)


def _day(days_from_today: int) -> date:
    return clock.today() + timedelta(days=days_from_today)


def _moment(days_ago: int) -> datetime:
    return clock.now() - timedelta(days=days_ago)


# --- removing -----------------------------------------------------------------------------------


def remove(db: Session, kb: KnowledgeBase) -> int:
    """Delete the sample projects with everything in them, and the sample accounts."""
    admin = find_admin(db)
    projects = sample_projects(db)
    for project in projects:
        documents = DocumentService(db, admin, kb)
        for document in documents.list_for_project(project.id):
            documents.delete(document.id)
        db.delete(project)
    for user in db.scalars(select(User).where(User.email.in_(DEMO_EMAILS))):
        db.delete(user)
    db.commit()
    return len(projects)


# --- command line -------------------------------------------------------------------------------


def _print_cast(cast: Cast, password: str) -> None:
    print(f"Added {len(PROJECTS)} sample projects. People in them:")
    for part, user in cast.items():
        login = f"password: {password}" if user.email in DEMO_EMAILS else "existing account"
        print(f"  {part.value:<10} {user.full_name:<12} {user.email}  ({login})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove", action="store_true", help="Delete the sample data again")
    args = parser.parse_args()
    with get_sessionmaker()() as db:
        try:
            if args.remove:
                print(f"Removed {remove(db, get_knowledge_base())} sample projects.")
            else:
                password = os.environ.get("WORKMIND_DEMO_PASSWORD") or secrets.token_urlsafe(9)
                _print_cast(seed(db, get_knowledge_base(), password), password)
        except AppError as exc:
            print(f"error: {exc.message}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
