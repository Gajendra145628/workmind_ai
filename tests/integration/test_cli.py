"""The admin command line: what it does, and what it says when something is wrong."""

import re
from collections.abc import Callable, Iterator
from contextlib import nullcontext

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app import cli
from app.kb.runtime import KnowledgeBase
from app.models.task import Task
from app.models.user import Role, User
from app.schemas.project import MemberAdd
from app.scripts import seed_demo
from app.scripts.demo_data import Part
from app.services import user_service
from app.services.project_service import ProjectService
from tests.conftest import DEFAULT_PASSWORD, Team

EMAIL = "boss@example.com"
CREATE_ADMIN = ["create-admin", "--email", EMAIL, "--name", "Boss"]
runner = CliRunner()


@pytest.fixture(autouse=True)
def _use_test_resources(
    db: Session, kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Commands get the test's session, so what they write is rolled back afterwards."""
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: lambda: nullcontext(db))
    monkeypatch.setattr(cli, "get_knowledge_base", lambda: kb)
    monkeypatch.delenv(cli.ADMIN_PASSWORD_VARIABLE, raising=False)
    monkeypatch.delenv(cli.DEMO_PASSWORD_VARIABLE, raising=False)
    yield


def _typed(*lines: str) -> str:
    return "".join(f"{line}\n" for line in lines)


# --- create-admin -------------------------------------------------------------------------------


def test_create_admin_asks_for_the_password_and_never_shows_it(db: Session) -> None:
    result = runner.invoke(cli.app, CREATE_ADMIN, input=_typed(DEFAULT_PASSWORD, DEFAULT_PASSWORD))
    assert result.exit_code == 0, result.output
    assert DEFAULT_PASSWORD not in result.output
    user = user_service.authenticate(db, EMAIL, DEFAULT_PASSWORD)
    assert user.role == Role.ADMIN


def test_create_admin_asks_for_everything_left_out(db: Session) -> None:
    answers = _typed(EMAIL, "Boss", DEFAULT_PASSWORD, DEFAULT_PASSWORD)
    result = runner.invoke(cli.app, ["create-admin"], input=answers)
    assert result.exit_code == 0, result.output
    assert user_service.authenticate(db, EMAIL, DEFAULT_PASSWORD).full_name == "Boss"


def test_create_admin_takes_the_password_from_the_environment(db: Session) -> None:
    env = {cli.ADMIN_PASSWORD_VARIABLE: DEFAULT_PASSWORD}
    result = runner.invoke(cli.app, CREATE_ADMIN, env=env)
    assert result.exit_code == 0, result.output
    assert user_service.authenticate(db, EMAIL, DEFAULT_PASSWORD)


@pytest.mark.parametrize(
    ("email", "password", "problem"),
    [("not-an-email", DEFAULT_PASSWORD, "email:"), (EMAIL, "short", "password:")],
)
def test_create_admin_explains_bad_input(
    db: Session, email: str, password: str, problem: str
) -> None:
    args = ["create-admin", "--email", email, "--name", "Boss"]
    result = runner.invoke(cli.app, args, input=_typed(password, password))
    assert result.exit_code == 1
    assert f"Error: {problem}" in result.output
    assert user_service.get_by_email(db, email) is None


def test_create_admin_refuses_an_email_in_use(make_user: Callable[..., User]) -> None:
    make_user(email=EMAIL)
    result = runner.invoke(cli.app, CREATE_ADMIN, input=_typed(DEFAULT_PASSWORD, DEFAULT_PASSWORD))
    assert result.exit_code == 1
    assert "already exists" in result.output


# --- reindex ------------------------------------------------------------------------------------


def test_reindex_restores_a_lost_index(db: Session, kb: KnowledgeBase, team: Team) -> None:
    seed_demo.seed(db, kb, DEFAULT_PASSWORD)
    sample = next(p for p in seed_demo.sample_projects(db) if p.name == "Customer Portal")
    before = kb.vectors.count(sample.id)
    kb.vectors.replace_all(sample.id, [], kb.embedder.embed([]))

    result = runner.invoke(cli.app, ["reindex"])

    assert result.exit_code == 0, result.output
    assert f"Customer Portal: {before} passages indexed" in result.output
    assert f"{team.project.name}: 0 passages indexed" in result.output
    assert before > 0
    assert kb.vectors.count(sample.id) == before


def test_reindex_can_do_one_project(db: Session, team: Team) -> None:
    result = runner.invoke(cli.app, ["reindex", "--project-id", str(team.project.id)])
    assert result.exit_code == 0, result.output
    assert result.output.count("passages indexed") == 1


def test_reindex_reports_an_unknown_project(kb: KnowledgeBase) -> None:
    result = runner.invoke(cli.app, ["reindex", "--project-id", "999999"])
    assert result.exit_code == 1
    assert "Project 999999 not found" in result.output


# --- sample data --------------------------------------------------------------------------------


def test_seed_prints_a_password_that_works(db: Session, team: Team) -> None:
    result = runner.invoke(cli.app, ["seed"])
    assert result.exit_code == 0, result.output
    login = re.search(r"(sana\.demo@example\.com)  \(password: (\S+)\)", result.output)
    assert login is not None
    assert user_service.authenticate(db, login[1], login[2])
    assert f"{team.manager.email}  (existing account)" in result.output


def test_unseed_asks_first(db: Session, kb: KnowledgeBase, team: Team) -> None:
    seed_demo.seed(db, kb, DEFAULT_PASSWORD)

    declined = runner.invoke(cli.app, ["unseed"], input="n\n")
    assert declined.exit_code == 1
    assert "Customer Portal" in declined.output
    assert seed_demo.sample_projects(db)

    accepted = runner.invoke(cli.app, ["unseed"], input="y\n")
    assert accepted.exit_code == 0, accepted.output
    assert not seed_demo.sample_projects(db)


def test_unseed_without_sample_data_changes_nothing(team: Team) -> None:
    result = runner.invoke(cli.app, ["unseed", "--yes"])
    assert result.exit_code == 1
    assert "no sample data" in result.output


# --- database problems --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (OperationalError("", {}, Exception()), cli.DATABASE_DOWN),
        (ProgrammingError("", {}, Exception()), cli.TABLES_MISSING),
    ],
)
def test_database_problems_are_explained(
    monkeypatch: pytest.MonkeyPatch, error: Exception, message: str
) -> None:
    def broken_sessionmaker() -> None:
        raise error

    monkeypatch.setattr(cli, "get_sessionmaker", broken_sessionmaker)
    result = runner.invoke(cli.app, ["reindex"])
    assert result.exit_code == 1
    assert message in result.output
    assert "Traceback" not in result.output


def test_unseed_keeps_a_sample_persons_tasks_in_other_projects(
    db: Session, kb: KnowledgeBase, team: Team, make_task: Callable[..., Task]
) -> None:
    cast = seed_demo.seed(db, kb, DEFAULT_PASSWORD)
    sana = cast[Part.DESIGNER]
    ProjectService(db, team.manager).add_member(team.project.id, MemberAdd(user_id=sana.id))
    task = make_task(team.project, sana, assignee_id=sana.id)

    result = runner.invoke(cli.app, ["unseed", "--yes"])

    assert result.exit_code == 0, result.output
    db.refresh(task)
    assert (task.project_id, task.assignee_id) == (team.project.id, None)
