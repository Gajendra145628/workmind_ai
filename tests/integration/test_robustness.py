"""Input the API must refuse or survive, and rules that have to hold when roles change."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.core.errors import LLMUnavailableError
from app.main import app
from app.models.document import Document, DocumentStatus
from app.models.task import Task, TaskStatus
from app.schemas.task import StatusChange
from app.services.ingestion_service import INTERRUPTED, fail_interrupted_documents
from app.services.task_service import TaskService
from tests.conftest import Team, auth_headers

API = "/api/v1"
TOO_LARGE_ID = 99_999_999_999
TEXT_REQUESTS = [
    ("projects", {"name": "{text}"}),
    ("projects/{project}/tasks", {"title": "{text}"}),
    ("projects/{project}/work-updates", {"content": "{text}"}),
    ("projects/{project}/meetings", {"title": "{text}", "notes": "{text}"}),
    ("me/standup", {"content": "{text}"}),
]


@pytest.fixture
def tolerant_client(client: TestClient) -> TestClient:
    """Returns the 500 response instead of re-raising, as a real server does."""
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("text", ["   ", "a\x00b"], ids=["blank", "nul"])
@pytest.mark.parametrize(("path", "body"), TEXT_REQUESTS)
def test_unusable_text_is_refused(
    tolerant_client: TestClient, team: Team, path: str, body: dict[str, str], text: str
) -> None:
    response = tolerant_client.post(
        f"{API}/{path.format(project=team.project.id)}",
        json={field: value.format(text=text) for field, value in body.items()},
        headers=auth_headers(team.manager),
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("path", ["projects/{id}", "tasks/{id}", "documents/{id}", "meetings/{id}"])
def test_ids_beyond_the_integer_range_are_refused(
    tolerant_client: TestClient, team: Team, path: str
) -> None:
    url = f"{API}/{path.format(id=TOO_LARGE_ID)}"
    response = tolerant_client.get(url, headers=auth_headers(team.manager))
    assert (response.status_code, response.json()["code"]) == (422, "invalid_value")


def test_passwords_are_not_trimmed(client: TestClient) -> None:
    account = {"email": "pad@example.com", "full_name": " Pad ", "password": " padded pass "}
    assert client.post(f"{API}/auth/register", json=account).json()["full_name"] == "Pad"

    def _login(password: str) -> int:
        form = {"username": account["email"], "password": password}
        return client.post(f"{API}/auth/login", data=form).status_code

    assert _login(" padded pass ") == 200
    assert _login("padded pass") == 401


# --- roles --------------------------------------------------------------------------------------


DEMOTION = {"role": "EMPLOYEE"}
DEACTIVATION = {"is_active": False}


def _update_manager_account(client: TestClient, team: Team, changes: dict) -> Response:
    url = f"{API}/users/{team.manager.id}"
    return client.patch(url, json=changes, headers=auth_headers(team.admin))


def _add_second_manager(client: TestClient, team: Team) -> None:
    response = client.post(
        f"{API}/projects/{team.project.id}/members",
        json={"user_id": team.admin.id, "project_role": "MANAGER"},
        headers=auth_headers(team.manager),
    )
    assert response.status_code == 201


def _manager_membership(client: TestClient, team: Team) -> dict:
    url = f"{API}/projects/{team.project.id}/members"
    members = client.get(url, headers=auth_headers(team.admin)).json()
    return next(m for m in members if m["user_id"] == team.manager.id)


@pytest.mark.parametrize("changes", [DEMOTION, DEACTIVATION])
def test_a_projects_only_manager_cannot_be_demoted_or_deactivated(
    client: TestClient, team: Team, changes: dict
) -> None:
    response = _update_manager_account(client, team, changes)

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Pat Manager is the only manager of Apollo. Choose another manager first."
    )
    membership = _manager_membership(client, team)
    assert (membership["account_role"], membership["project_role"]) == (
        "PROJECT_MANAGER",
        "MANAGER",
    )
    # Their account still works, so they can hand the project over.
    assert client.get(f"{API}/users/me", headers=auth_headers(team.manager)).status_code == 200


def test_an_archived_project_does_not_block_a_deactivation(client: TestClient, team: Team) -> None:
    url = f"{API}/projects/{team.project.id}/archive"
    assert client.post(url, headers=auth_headers(team.manager)).status_code == 200
    assert _update_manager_account(client, team, DEACTIVATION).status_code == 200


def test_reactivated_managers_come_back_as_plain_members(client: TestClient, team: Team) -> None:
    _add_second_manager(client, team)
    assert _update_manager_account(client, team, DEACTIVATION).status_code == 200
    assert _update_manager_account(client, team, {"is_active": True}).status_code == 200
    assert _manager_membership(client, team)["project_role"] == "MEMBER"


def test_a_deactivated_manager_does_not_count_as_the_other_manager(
    client: TestClient, db: Session, team: Team
) -> None:
    _add_second_manager(client, team)
    team.manager.is_active = False  # as left by versions that kept the MANAGER role
    db.commit()
    assert _change_role(client, team, team.admin.id, "MEMBER", actor=team.admin)[0] == 422


def test_demotion_ends_project_manager_rights(client: TestClient, team: Team) -> None:
    _add_second_manager(client, team)
    assert _update_manager_account(client, team, DEMOTION).status_code == 200
    url = f"{API}/projects/{team.project.id}"

    refused = client.patch(url, json={"name": "Mine"}, headers=auth_headers(team.manager))

    assert refused.status_code == 403
    demoted = _manager_membership(client, team)
    assert (demoted["account_role"], demoted["project_role"]) == ("EMPLOYEE", "MEMBER")


def test_promotion_to_admin_keeps_project_manager_role(client: TestClient, team: Team) -> None:
    assert _update_manager_account(client, team, {"role": "ADMIN"}).status_code == 200
    assert _manager_membership(client, team)["project_role"] == "MANAGER"


def _change_role(client: TestClient, team: Team, user_id: int, role: str, actor=None) -> tuple:
    response = client.patch(
        f"{API}/projects/{team.project.id}/members/{user_id}",
        json={"project_role": role},
        headers=auth_headers(actor or team.manager),
    )
    return response.status_code, response.json()


def test_member_role_can_be_changed_both_ways(client: TestClient, team: Team) -> None:
    url = f"{API}/projects/{team.project.id}/members"
    client.post(url, json={"user_id": team.admin.id}, headers=auth_headers(team.manager))

    status, member = _change_role(client, team, team.admin.id, "MANAGER")
    assert (status, member["project_role"]) == (200, "MANAGER")
    status, member = _change_role(client, team, team.admin.id, "MEMBER")
    assert (status, member["project_role"]) == (200, "MEMBER")


def test_member_role_rules(client: TestClient, team: Team) -> None:
    assert _change_role(client, team, team.alice.id, "MANAGER")[0] == 422  # employee account
    assert _change_role(client, team, team.manager.id, "MEMBER")[0] == 422  # last manager
    assert _change_role(client, team, team.outsider.id, "MEMBER")[0] == 404
    assert _change_role(client, team, team.bob.id, "MEMBER", actor=team.alice)[0] == 403


# --- archived projects --------------------------------------------------------------------------


def test_archived_projects_leave_personal_lists(
    client: TestClient, db: Session, team: Team, make_task: Callable[..., Task]
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    TaskService(db, team.alice).change_status(task.id, StatusChange(status=TaskStatus.IN_PROGRESS))
    archive_url = f"{API}/projects/{team.project.id}/archive"
    client.post(archive_url, headers=auth_headers(team.manager))
    mine = auth_headers(team.alice)

    assert client.get(f"{API}/me/tasks", headers=mine).json() == []
    everything = client.get(f"{API}/me/tasks?include_archived=true", headers=mine).json()
    assert [t["id"] for t in everything] == [task.id]
    counts = client.get(f"{API}/me/dashboard", headers=mine).json()["open_task_counts"]
    assert counts["IN_PROGRESS"] == 0
    draft = client.post(f"{API}/me/standup/draft", headers=mine).json()
    assert draft["facts"]["in_progress"] == []


# --- documents ----------------------------------------------------------------------------------


def _upload(kb_client: TestClient, team: Team, content: bytes) -> dict:
    headers = auth_headers(team.manager)
    url = f"{API}/projects/{team.project.id}/documents"
    uploaded = kb_client.post(url, files={"file": ("notes.txt", content)}, headers=headers).json()
    return kb_client.get(f"{API}/documents/{uploaded['id']}", headers=headers).json()


def test_nul_characters_in_a_document_are_dropped(kb_client: TestClient, team: Team) -> None:
    assert _upload(kb_client, team, b"deploy\x00 on Friday")["status"] == "READY"


def test_a_document_of_only_nul_characters_has_no_text(kb_client: TestClient, team: Team) -> None:
    document = _upload(kb_client, team, b"\x00\x00")
    assert (document["status"], "no extractable text" in document["error"]) == ("FAILED", True)


def test_interrupted_indexing_can_be_retried(
    kb_client: TestClient, db: Session, team: Team
) -> None:
    document_id = _upload(kb_client, team, b"deploy on Friday")["id"]
    document = db.get(Document, document_id)
    document.status = DocumentStatus.PROCESSING
    db.commit()

    assert fail_interrupted_documents(db) == 1
    db.refresh(document)
    assert (document.status, document.error) == (DocumentStatus.FAILED, INTERRUPTED)

    headers = auth_headers(team.manager)
    kb_client.post(f"{API}/documents/{document_id}/reindex", headers=headers)
    db.refresh(document)
    assert document.status == DocumentStatus.READY


# --- language model -----------------------------------------------------------------------------


def test_an_invalid_gemini_key_is_named_as_the_problem() -> None:
    from app.ai.llm import GeminiClient, GeminiSettings, LLMRequest

    class _RejectedKeyError(Exception):
        code = 400

    class _Models:
        def generate_content(self, **_: object) -> None:
            raise _RejectedKeyError("400 INVALID_ARGUMENT ... 'reason': 'API_KEY_INVALID'")

    class _Sdk:
        models = _Models()

    gemini = GeminiClient(_Sdk(), GeminiSettings("bad", "any-model", 1, 1))
    with pytest.raises(LLMUnavailableError, match="check GEMINI_API_KEY"):
        gemini.generate(LLMRequest("system", "prompt"))
