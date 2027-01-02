"""Contract tests: the UI client against the real API (TestClient is an httpx.Client)."""

from collections.abc import Callable
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai.llm import FakeLLM
from app.ai.messages import AssistantMessage, ToolCall
from app.ai.runtime import get_llm
from app.main import app
from app.models.task import Task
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


def test_assistant_conversation_and_confirmed_proposal(
    client: TestClient, team: Team, make_task: Callable[..., Task]
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    proposal = ToolCall("update_task_status", {"task_id": task.id, "status": "IN_PROGRESS"})
    llm = FakeLLM(
        chat_replies=[
            AssistantMessage(tool_calls=(proposal,)),
            AssistantMessage(text="Press Confirm to start it."),
        ]
    )
    app.dependency_overrides[get_llm] = lambda: llm
    ui = _signed_in(client, team.alice)

    conversation = ui.start_conversation()
    reply = ui.send_message(conversation["id"], "start task")
    [action] = reply["actions"]

    assert reply["content"] == "Press Confirm to start it."
    assert [c["title"] for c in ui.list_conversations()] == ["start task"]
    assert len(ui.conversation_messages(conversation["id"])) == 2
    assert ui.confirm_action(action["id"])["status"] == "CONFIRMED"
    assert ui.my_tasks()[0]["status"] == "IN_PROGRESS"
    with pytest.raises(ApiError) as caught:
        ui.reject_action(action["id"])
    assert caught.value.status_code == 409


def test_meeting_review_report_and_standup(client: TestClient, team: Team) -> None:
    analysis = (
        '{"summary": "Sync.", "action_items": [{"title": "Fix login", "owner": "Bob"}, '
        '{"title": "Write docs"}]}'
    )
    llm = FakeLLM(responses=[analysis, "All fine."])
    app.dependency_overrides[get_llm] = lambda: llm
    ui = _signed_in(client, team.manager)

    meeting = ui.submit_meeting(team.project.id, "Sync", "Bob fixes login. Docs needed.")
    login, docs = (item["id"] for item in meeting["action_items"])
    edited = ui.update_action_item(meeting["id"], docs, {"owner_id": team.alice.id})
    assert edited["action_items"][1]["owner_id"] == team.alice.id
    confirmed = ui.confirm_action_items(meeting["id"], [login])
    assert confirmed["action_items"][0]["task_id"] is not None
    assert ui.reject_action_items(meeting["id"], [docs])["action_items"][1]["status"] == "REJECTED"
    assert [m["id"] for m in ui.list_meetings(team.project.id)] == [meeting["id"]]

    report = ui.project_report(team.project.id)
    assert (report["narrative"], report["metrics"]["total"]) == ("All fine.", 1)
    assert ui.draft_standup()["draft"] == "All fine."
    assert ui.save_standup("Did things")["content"] == "Did things"
    assert [s["content"] for s in ui.my_standups()] == ["Did things"]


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


# --- projects, members, tasks, users ------------------------------------------------------------


def test_project_lifecycle(client: TestClient, team: Team) -> None:
    ui = _signed_in(client, team.manager)
    project = ui.create_project(
        {"name": "Gemini", "start_date": date(2026, 12, 1), "target_date": date(2027, 1, 31)}
    )
    assert (project["start_date"], project["target_date"]) == ("2026-12-01", "2027-01-31")

    assert ui.update_project(project["id"], {"status": "ON_HOLD"})["status"] == "ON_HOLD"
    ui.add_member(project["id"], team.alice.id, "MEMBER")
    assert {m["user_id"] for m in ui.list_members(project["id"])} == {
        team.manager.id,
        team.alice.id,
    }
    ui.remove_member(project["id"], team.alice.id)
    assert ui.archive_project(project["id"])["archived_at"] is not None
    assert project["id"] not in {p["id"] for p in ui.list_projects()}
    assert project["id"] in {p["id"] for p in ui.list_projects(include_archived=True)}
    assert ui.restore_project(project["id"])["archived_at"] is None
    assert project["id"] in {p["id"] for p in ui.list_projects()}


def test_task_lifecycle_and_filters(client: TestClient, team: Team) -> None:
    manager = _signed_in(client, team.manager)
    alice = _signed_in(client, team.alice)
    created = manager.create_task(
        team.project.id, {"title": "Ship it", "assignee_id": team.alice.id, "priority": "HIGH"}
    )
    manager.create_task(team.project.id, {"title": "Other", "priority": "LOW"})

    by_priority = manager.list_tasks(team.project.id, {"priority": "HIGH", "overdue": False})
    assert [t["title"] for t in by_priority] == ["Ship it"]
    by_status = manager.list_tasks(team.project.id, {"status": ["TODO"], "assignee_id": None})
    assert len(by_status) == 2
    assert [t["id"] for t in alice.my_tasks()] == [created["id"]]

    alice.change_task_status(created["id"], "IN_PROGRESS")
    alice.add_work_update(team.project.id, "Halfway there", created["id"])
    assert [h["to_status"] for h in alice.task_history(created["id"])] == ["TODO", "IN_PROGRESS"]
    assert alice.list_work_updates(team.project.id)[0]["content"] == "Halfway there"
    assert manager.update_task(created["id"], {"priority": "URGENT"})["priority"] == "URGENT"
    assert manager.archive_task(created["id"])["archived_at"] is not None
    assert manager.project_metrics(team.project.id)["total"] == 1


def test_blocking_without_a_note_is_explained(client: TestClient, team: Team) -> None:
    manager = _signed_in(client, team.manager)
    task = manager.create_task(team.project.id, {"title": "Ship it"})
    with pytest.raises(ApiError, match="note"):
        manager.change_task_status(task["id"], "BLOCKED")


def test_user_admin_calls(client: TestClient, team: Team) -> None:
    admin = _signed_in(client, team.admin)
    assert team.bob.id in {u["id"] for u in admin.list_users()}
    assert team.bob.id in {u["id"] for u in _signed_in(client, team.manager).user_directory()}
    assert admin.open_work(team.manager.id)["only_manager_of"] == [team.project.name]
    assert admin.update_user(team.bob.id, {"role": "PROJECT_MANAGER"})["role"] == "PROJECT_MANAGER"
    with pytest.raises(ApiError) as caught:
        _signed_in(client, team.alice).user_directory()
    assert caught.value.status_code == 403
