"""The sample data: complete, readable by the right people, and removable without a trace."""

from collections.abc import Callable

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.kb.runtime import KnowledgeBase
from app.models.document import Document, DocumentStatus
from app.models.meeting import Meeting, MeetingActionItem
from app.models.project import Project
from app.models.task import Task, TaskStatus
from app.models.user import Role, User
from app.scripts import seed_demo
from app.scripts.demo_data import PROJECTS, Part
from app.services.project_service import ProjectService
from tests.conftest import DEFAULT_PASSWORD, Team


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_seeding_fills_every_page(db: Session, kb: KnowledgeBase, team: Team) -> None:
    cast = seed_demo.seed(db, kb, DEFAULT_PASSWORD)

    assert (cast[Part.LEAD], cast[Part.DEVELOPER]) == (team.manager, team.alice)
    tasks = list(db.scalars(select(Task)))
    assert {task.status for task in tasks} == set(TaskStatus)
    assert any(task.is_overdue for task in tasks)
    assert all(task.completed_at for task in tasks if task.status == TaskStatus.COMPLETED)
    assert {d.status for d in db.scalars(select(Document))} == {DocumentStatus.READY}
    items = list(db.scalars(select(MeetingActionItem)))
    assert items and all(item.owner_id for item in items)
    notes = db.scalars(select(Meeting.notes)).one()
    assert "{" not in notes


def test_people_see_only_their_sample_projects(db: Session, kb: KnowledgeBase, team: Team) -> None:
    cast = seed_demo.seed(db, kb, DEFAULT_PASSWORD)
    names = {project.name for project in ProjectService(db, cast[Part.DEVELOPER]).list_visible()}
    assert names == {team.project.name, "Customer Portal", "Mobile App"}


def test_seeding_twice_is_refused(db: Session, kb: KnowledgeBase, team: Team) -> None:
    seed_demo.seed(db, kb, DEFAULT_PASSWORD)
    with pytest.raises(ConflictError, match="already there"):
        seed_demo.seed(db, kb, DEFAULT_PASSWORD)
    assert _count(db, Project) == len(PROJECTS) + 1


def test_an_admin_is_needed(db: Session, kb: KnowledgeBase, make_user: Callable[..., User]) -> None:
    make_user(Role.EMPLOYEE)
    with pytest.raises(NotFoundError, match="admin"):
        seed_demo.seed(db, kb, DEFAULT_PASSWORD)


def test_removing_keeps_everything_else(
    db: Session, kb: KnowledgeBase, team: Team, make_task: Callable[..., Task]
) -> None:
    own_task = make_task(team.project, team.manager)
    models = (Project, User, Task, Document, Meeting)
    before = [_count(db, model) for model in models]
    seed_demo.seed(db, kb, DEFAULT_PASSWORD)

    assert seed_demo.remove(db, kb) == len(PROJECTS)

    assert [_count(db, model) for model in models] == before
    assert db.get(Task, own_task.id) is not None
    assert not [path for path in kb.files.path_for("").rglob("*.md")]
