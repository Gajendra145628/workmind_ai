"""A real API server for the end-to-end tests.

Unlike the other database tests, nothing is rolled back or replaced: requests travel over HTTP,
each one commits in its own session, and documents are indexed in the background. Only the
language model is scripted. The test database is emptied after every test instead.
"""

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import pytest
import uvicorn
from sqlalchemy import Engine, text
from typer.testing import CliRunner

from app import cli
from app.ai.llm import FakeLLM
from app.ai.runtime import get_llm
from app.db.base import Base
from app.main import app
from tests.conftest import DEFAULT_PASSWORD
from ui.api_client import WorkMindClient

ADMIN_EMAIL = "ada@example.com"
WAIT_SECONDS = 15
POLL_SECONDS = 0.05


def wait_until(is_done: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not is_done():
        if time.monotonic() > deadline:
            pytest.fail(f"Gave up after {WAIT_SECONDS} seconds waiting for {what}")
        time.sleep(POLL_SECONDS)


@dataclass
class LiveApp:
    """The running app, as the people using it see it."""

    url: str
    llm: FakeLLM = field(default_factory=FakeLLM)

    def create_admin(self) -> WorkMindClient:
        """The first admin comes from the command line, as in the setup guide."""
        result = CliRunner().invoke(
            cli.app,
            ["create-admin", "--email", ADMIN_EMAIL, "--name", "Ada Admin"],
            env={cli.ADMIN_PASSWORD_VARIABLE: DEFAULT_PASSWORD},
        )
        assert result.exit_code == 0, result.output
        return self.sign_in(ADMIN_EMAIL)

    def sign_up(self, full_name: str) -> WorkMindClient:
        email = f"{full_name.split()[0].lower()}@example.com"
        WorkMindClient.connect(self.url).register(email, full_name, DEFAULT_PASSWORD)
        return self.sign_in(email)

    def sign_in(self, email: str) -> WorkMindClient:
        client = WorkMindClient.connect(self.url)
        client.login(email, DEFAULT_PASSWORD)
        return client


@pytest.fixture(scope="session")
def server_url(engine: Engine) -> Iterator[str]:
    """`engine` has rebuilt the test database, which the server uses through DATABASE_URL."""
    config = uvicorn.Config(app, host="127.0.0.1", port=0, ws="none", log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="e2e-api", daemon=True)
    thread.start()
    wait_until(lambda: server.started, "the API to start")
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(WAIT_SECONDS)


@pytest.fixture
def live(server_url: str, engine: Engine) -> Iterator[LiveApp]:
    running = LiveApp(server_url)
    app.dependency_overrides[get_llm] = lambda: running.llm
    yield running
    app.dependency_overrides.clear()
    _empty_database(engine)


def _empty_database(engine: Engine) -> None:
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))
