"""Shared fixtures.

Unit tests need nothing external. Integration tests request `db` / `client`, which use a real
PostgreSQL database (TEST_DATABASE_URL). The schema is rebuilt with Alembic once per run, and every
test runs inside a transaction that is rolled back, so tests are isolated and fast.

If the database is unreachable, DB tests are skipped locally but fail when REQUIRE_DB=1 (CI).
"""

import os
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Must be configured before anything imports app settings.
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("JWT_SECRET", "test-only-secret-" + "x" * 40)
os.environ["BCRYPT_ROUNDS"] = "4"  # minimum cost: hashing is exercised, just not slowly
os.environ["EMBEDDING_PROVIDER"] = "hashing"  # never download a model in the default test run
os.environ["LLM_PROVIDER"] = "fake"  # never call a paid API in the default test run
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="workmind-test-data-")
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://workmind:workmind@localhost:5432/workmind_test"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.ai.llm import GeminiClient, GeminiSettings  # noqa: E402
from app.api.deps import get_ingestion_runner  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.kb.embedder import HashingEmbedder  # noqa: E402
from app.kb.runtime import KnowledgeBase, build_knowledge_base, get_knowledge_base  # noqa: E402
from app.main import app  # noqa: E402
from app.models.project import Project, ProjectRole  # noqa: E402
from app.models.task import Task  # noqa: E402
from app.models.user import Role, User  # noqa: E402
from app.schemas.project import MemberAdd, ProjectCreate  # noqa: E402
from app.schemas.task import TaskCreate  # noqa: E402
from app.schemas.user import UserCreate  # noqa: E402
from app.services import user_service  # noqa: E402
from app.services.ingestion_service import IngestionService  # noqa: E402
from app.services.project_service import ProjectService  # noqa: E402
from app.services.task_service import TaskService  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PASSWORD = "correct-horse-battery"


def alembic_config(url: str = TEST_DATABASE_URL) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    return cfg


def _reset_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    eng = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    try:
        with eng.connect():
            pass
    except OperationalError as exc:
        eng.dispose()
        message = f"PostgreSQL not reachable at {TEST_DATABASE_URL}: {exc.orig}"
        if os.environ.get("REQUIRE_DB") == "1":
            pytest.fail(message)
        pytest.skip(message)

    _reset_schema(eng)
    command.upgrade(alembic_config(), "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Session bound to an outer transaction; service-level commits become savepoints."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    counter = iter(range(1, 10_000))

    def _make(
        role: Role = Role.EMPLOYEE,
        *,
        email: str | None = None,
        full_name: str | None = None,
        password: str = DEFAULT_PASSWORD,
        is_active: bool = True,
    ) -> User:
        n = next(counter)
        user = user_service.register(
            db,
            UserCreate(
                email=email or f"{role.value.lower()}{n}@example.com",
                full_name=full_name or f"{role.value.title()} {n}",
                password=password,
            ),
            role=role,
        )
        if not is_active:
            user.is_active = False
            db.commit()
        return user

    return _make


def auth_headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, {'role': user.role.value})}"}


@pytest.fixture
def headers_for() -> Callable[[User], dict[str, str]]:
    return auth_headers


@pytest.fixture
def make_project(db: Session) -> Callable[..., Project]:
    """Create a project managed by `manager`, with optional extra members/managers."""

    def _make(
        manager: User,
        *,
        members: Sequence[User] = (),
        managers: Sequence[User] = (),
        name: str = "Apollo",
    ) -> Project:
        service = ProjectService(db, manager)
        project = service.create(ProjectCreate(name=name))
        for user, role in [(u, ProjectRole.MEMBER) for u in members] + [
            (u, ProjectRole.MANAGER) for u in managers
        ]:
            service.add_member(project.id, MemberAdd(user_id=user.id, project_role=role))
        return project

    return _make


@pytest.fixture
def make_task(db: Session) -> Callable[..., Task]:
    def _make(project: Project, actor: User, title: str = "Write spec", **fields: Any) -> Task:
        return TaskService(db, actor).create(project.id, TaskCreate(title=title, **fields))

    return _make


@dataclass
class Team:
    """A standard cast: one project with a manager and two employees, plus outsiders."""

    project: Project
    manager: User
    alice: User
    bob: User
    outsider: User
    admin: User


@pytest.fixture
def team(make_user: Callable[..., User], make_project: Callable[..., Project]) -> Team:
    manager = make_user(Role.PROJECT_MANAGER, full_name="Pat Manager")
    alice = make_user(Role.EMPLOYEE, full_name="Alice")
    bob = make_user(Role.EMPLOYEE, full_name="Bob")
    outsider = make_user(Role.EMPLOYEE, full_name="Olly Outsider")
    admin = make_user(Role.ADMIN, full_name="Ada Admin")
    project = make_project(manager, members=[alice, bob])
    return Team(project, manager, alice, bob, outsider, admin)


# --- knowledge base -----------------------------------------------------------------------------


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Tests marked `live` (real model downloads / external APIs) run only with RUN_LIVE_TESTS=1."""
    if os.environ.get("RUN_LIVE_TESTS") == "1":
        return
    skip_live = pytest.mark.skip(reason="live test; set RUN_LIVE_TESTS=1 to run")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


@pytest.fixture
def kb(tmp_path: Path) -> KnowledgeBase:
    """Knowledge base in a temp dir with the fast, offline hashing embedder."""
    settings = get_settings().model_copy(update={"data_dir": tmp_path})
    return build_knowledge_base(settings, HashingEmbedder())


@pytest.fixture
def kb_client(client: TestClient, db: Session, kb: KnowledgeBase) -> TestClient:
    """API client whose uploads are indexed inline, inside the test's transaction."""
    app.dependency_overrides[get_knowledge_base] = lambda: kb
    app.dependency_overrides[get_ingestion_runner] = lambda: (
        lambda document_id: IngestionService(db, kb).ingest(document_id)
    )
    return client


# --- language model -----------------------------------------------------------------------------


def real_gemini() -> GeminiClient:
    """A real Gemini client for `live` tests; needs GEMINI_API_KEY in the environment."""
    settings = get_settings()
    return GeminiClient.from_settings(
        GeminiSettings(
            api_key=os.environ["GEMINI_API_KEY"],
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    )
