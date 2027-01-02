"""The admin command line. Run it from the repo root with `bash scripts/workmind.sh <command>`.

Commands only read input and print results; the work happens in the services and `app.scripts`.
Problems a person can fix are shown as one line, never as a traceback.
"""

import os
import secrets
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Annotated, NoReturn

import typer
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.db.session import get_sessionmaker
from app.kb.runtime import get_knowledge_base
from app.models.project import Project
from app.models.user import Role
from app.repositories.project_repository import ProjectRepository
from app.schemas.user import UserCreate
from app.scripts import seed_demo
from app.services import user_service
from app.services.document_service import rebuild_index_from_database

ADMIN_PASSWORD_VARIABLE = "WORKMIND_ADMIN_PASSWORD"  # noqa: S105 - a variable name
DEMO_PASSWORD_VARIABLE = "WORKMIND_DEMO_PASSWORD"  # noqa: S105 - a variable name
DEMO_PASSWORD_BYTES = 9
DATABASE_DOWN = (
    "Can't connect to the database. Check that PostgreSQL is running and that DATABASE_URL "
    "in .env is right."
)
TABLES_MISSING = "The database tables are missing or out of date. Run: alembic upgrade head"

app = typer.Typer(
    help="Admin commands for WorkMind AI.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_show_locals=False,  # a traceback must never print a password
)


@app.command()
def create_admin(
    email: Annotated[str, typer.Option(prompt=True, help="Used to sign in.")],
    name: Annotated[str, typer.Option(prompt="Full name", help="Shown in the app.")],
) -> None:
    """Create an admin account. The password is asked for, and never shown."""
    with _database() as db:
        data = UserCreate(email=email, full_name=name, password=_admin_password())
        user = user_service.register(db, data, role=Role.ADMIN)
        typer.echo(f"Created admin {user.full_name} ({user.email}).")


@app.command()
def reindex(
    project_id: Annotated[
        int | None, typer.Option(help="Only this project. Leave out for every project.")
    ] = None,
) -> None:
    """Rebuild the document search from the database.

    Use it after changing EMBEDDING_MODEL, restoring a backup, or losing the data/faiss folder.
    """
    with _database() as db:
        projects = _projects_to_reindex(db, project_id)
        kb = get_knowledge_base()
        for project in projects:
            count = rebuild_index_from_database(db, kb, project.id)
            typer.echo(f"{project.name}: {count} passages indexed")
    typer.echo("Done. If WorkMind is running, restart it to use the new index.")


@app.command()
def seed() -> None:
    """Add sample projects, tasks, documents and a meeting to try the app with."""
    password = os.environ.get(DEMO_PASSWORD_VARIABLE) or secrets.token_urlsafe(DEMO_PASSWORD_BYTES)
    with _database() as db:
        cast = seed_demo.seed(db, get_knowledge_base(), password)
        _print_cast(cast, password)


@app.command()
def unseed(
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask for confirmation.")] = False,
) -> None:
    """Delete the sample projects, with everything in them, and the sample accounts."""
    with _database() as db:
        names = [project.name for project in seed_demo.sample_projects(db)]
        if not names:
            raise NotFoundError("There is no sample data to delete")
        if not yes:
            _confirm_removal(names)
        removed = seed_demo.remove(db, get_knowledge_base())
        typer.echo(f"Deleted {removed} sample projects and the sample accounts.")


@contextmanager
def _database() -> Iterator[Session]:
    """A database session that turns expected problems into a one-line message."""
    try:
        with get_sessionmaker()() as db:
            yield db
    except AppError as exc:
        _fail(exc.message)
    except ValidationError as exc:
        _fail("; ".join(f"{error['loc'][-1]}: {error['msg']}" for error in exc.errors()))
    except OperationalError:
        _fail(DATABASE_DOWN)
    except ProgrammingError:
        _fail(TABLES_MISSING)


def _fail(message: str) -> NoReturn:
    typer.secho(f"Error: {message}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=1)


def _admin_password() -> str:
    """Typed by the person, so it never ends up in the shell history; or from the environment."""
    return os.environ.get(ADMIN_PASSWORD_VARIABLE) or typer.prompt(
        "Password (at least 8 characters)", hide_input=True, confirmation_prompt=True
    )


def _projects_to_reindex(db: Session, project_id: int | None) -> list[Project]:
    projects = ProjectRepository(db)
    if project_id is None:
        return projects.list_all(include_archived=True)
    project = projects.find(project_id)
    if project is None:
        raise NotFoundError(f"Project {project_id} not found")
    return [project]


def _print_cast(cast: seed_demo.Cast, password: str) -> None:
    typer.echo("Added the sample projects. People in them:")
    for user in cast.values():
        is_sample = user.email in seed_demo.DEMO_EMAILS
        login = f"password: {password}" if is_sample else "existing account"
        typer.echo(f"  {user.full_name:<12} {user.email}  ({login})")


def _confirm_removal(names: Sequence[str]) -> None:
    typer.echo(f"This deletes {', '.join(names)}, with everything added to them since.")
    typer.echo("The sample accounts go too; their tasks in other projects become unassigned.")
    typer.confirm("Continue?", abort=True)


if __name__ == "__main__":
    app(prog_name="bash scripts/workmind.sh")
