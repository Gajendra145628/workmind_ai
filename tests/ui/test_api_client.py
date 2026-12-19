"""Contract tests: the UI client against the real API (TestClient is an httpx.Client)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai.llm import FakeLLM
from app.ai.runtime import get_llm
from app.main import app
from app.models.user import Role, User
from tests.conftest import DEFAULT_PASSWORD, Team
from ui.api_client import NETWORK_ERROR_MESSAGE, ApiError, WorkMindClient


def _signed_in(http: TestClient, user: User) -> WorkMindClient:
    client = WorkMindClient(http)
    client.login(user.email, DEFAULT_PASSWORD)
    return client


def test_login_returns_user_and_authenticates_later_calls(client: TestClient, team: Team) -> None:
    ui = WorkMindClient(client)
    user = ui.login(team.alice.email, DEFAULT_PASSWORD)
    assert user["email"] == team.alice.email
    assert [project["name"] for project in ui.list_projects()] == [team.project.name]
    roles = {
        member["user_id"]: member["project_role"] for member in ui.list_members(team.project.id)
    }
    assert roles[team.manager.id] == "MANAGER"


def test_wrong_password_raises_readable_error(client: TestClient, team: Team) -> None:
    with pytest.raises(ApiError) as caught:
        WorkMindClient(client).login(team.alice.email, "wrong-password")
    assert caught.value.is_unauthorized
    assert "password" in caught.value.message.lower()


def test_register_validation_errors_name_the_field(client: TestClient) -> None:
    with pytest.raises(ApiError) as caught:
        WorkMindClient(client).register("not-an-email", "Sam", "short")
    assert caught.value.status_code == 422
    assert "email" in caught.value.message
    assert "password" in caught.value.message


def test_register_then_login(client: TestClient) -> None:
    ui = WorkMindClient(client)
    created = ui.register("sam@example.com", "Sam", "a-good-password")
    assert created["role"] == Role.EMPLOYEE
    assert ui.login("sam@example.com", "a-good-password")["id"] == created["id"]


def test_document_lifecycle(kb_client: TestClient, team: Team) -> None:
    ui = _signed_in(kb_client, team.manager)
    uploaded = ui.upload_document(team.project.id, "notes.md", b"# Deploy\nFridays with Helm.")
    assert uploaded["status"] == "PROCESSING"

    [listed] = ui.list_documents(team.project.id)
    assert (listed["filename"], listed["status"]) == ("notes.md", "READY")
    assert ui.reindex_document(listed["id"])["status"] == "PROCESSING"
    ui.delete_document(listed["id"])
    assert ui.list_documents(team.project.id) == []


def test_employee_upload_is_refused(kb_client: TestClient, team: Team) -> None:
    with pytest.raises(ApiError) as caught:
        _signed_in(kb_client, team.alice).upload_document(team.project.id, "a.md", b"hi")
    assert caught.value.status_code == 403


def test_ask_returns_answer_and_sources(kb_client: TestClient, team: Team) -> None:
    app.dependency_overrides[get_llm] = lambda: FakeLLM(responses=["Fridays [1]."])
    ui = _signed_in(kb_client, team.manager)
    ui.upload_document(team.project.id, "notes.md", b"# Deploy\nWe deploy Fridays with Helm.")

    response = ui.ask("deploy Fridays Helm", team.project.id)

    assert response["answer"] == "Fridays [1]."
    assert response["sources"][0]["document_name"] == "notes.md"


def test_logout_forgets_the_token(client: TestClient, team: Team) -> None:
    ui = _signed_in(client, team.alice)
    ui.logout()
    with pytest.raises(ApiError) as caught:
        ui.list_projects()
    assert caught.value.is_unauthorized


def test_network_failure_is_reported_plainly() -> None:
    def _refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    http = httpx.Client(transport=httpx.MockTransport(_refuse), base_url="http://api")
    with pytest.raises(ApiError) as caught:
        WorkMindClient(http).list_projects()
    assert (caught.value.status_code, caught.value.message) == (0, NETWORK_ERROR_MESSAGE)


def test_non_json_error_falls_back_to_status() -> None:
    http = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(502, text="Bad gateway")),
        base_url="http://api",
    )
    with pytest.raises(ApiError, match=r"Request failed \(502\)"):
        WorkMindClient(http).list_projects()
