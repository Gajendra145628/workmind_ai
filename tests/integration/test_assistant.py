"""The assistant end to end through the API: conversations, tool use with a scripted FakeLLM,
and the confirm-before-write flow for proposed changes."""

import os
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.agent import MAX_STEPS, STEP_LIMIT_ANSWER
from app.ai.llm import FakeLLM, UnconfiguredLLM
from app.ai.messages import AssistantMessage, ToolCall, ToolResultMessage, UserMessage
from app.ai.prompts import ADMIN_SCOPE, MEMBER_SCOPE
from app.ai.runtime import get_llm
from app.core.errors import PermissionDeniedError
from app.main import app
from app.models.meeting import Meeting
from app.models.project import Project
from app.models.task import Task, TaskStatus, WorkUpdate
from app.models.user import User
from app.services.company_service import CompanyService
from app.services.project_service import ProjectService
from tests.conftest import Team, real_gemini

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]
HANDBOOK = b"# Deployment\nWe deploy to Kubernetes every Friday using Helm charts.\n"


@pytest.fixture
def fake_llm() -> FakeLLM:
    llm = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: llm
    return llm


def _script(llm: FakeLLM, *calls: ToolCall, answer: str = "Done.") -> None:
    """The model calls each tool in turn, then answers."""
    llm.chat_replies = [AssistantMessage(tool_calls=(call,)) for call in calls]
    llm.chat_replies.append(AssistantMessage(text=answer))


def _tool_results(llm: FakeLLM) -> list[dict]:
    final_request = llm.chat_requests[-1]
    return [m.result for m in final_request.messages if isinstance(m, ToolResultMessage)]


def _start(client: TestClient, user: User, headers: Headers) -> int:
    resp = client.post(f"{API}/chat/conversations", json={}, headers=headers(user))
    assert resp.status_code == 201, resp.json()
    return resp.json()["id"]


def _send(client: TestClient, user: User, headers: Headers, conversation_id: int, text: str):
    return client.post(
        f"{API}/chat/conversations/{conversation_id}/messages",
        json={"content": text},
        headers=headers(user),
    )


def _ask(client: TestClient, user: User, headers: Headers, text: str) -> dict:
    resp = _send(client, user, headers, _start(client, user, headers), text)
    assert resp.status_code == 200, resp.json()
    return resp.json()


# --- conversations -------------------------------------------------------------------------------


def test_turn_is_stored_and_titles_the_conversation(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    conversation_id = _start(client, team.alice, headers_for)

    reply = _send(client, team.alice, headers_for, conversation_id, "  Hello   there ").json()

    assert (reply["role"], reply["content"]) == ("ASSISTANT", "This is a fake answer.")
    messages = client.get(
        f"{API}/chat/conversations/{conversation_id}/messages", headers=headers_for(team.alice)
    ).json()
    assert [(m["role"], m["content"]) for m in messages] == [
        ("USER", "Hello   there"),  # trimmed
        ("ASSISTANT", "This is a fake answer."),
    ]
    listed = client.get(f"{API}/chat/conversations", headers=headers_for(team.alice)).json()
    assert [(c["id"], c["title"]) for c in listed] == [(conversation_id, "Hello there")]


def test_history_is_replayed_and_prompt_names_the_users_projects(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    conversation_id = _start(client, team.alice, headers_for)
    _send(client, team.alice, headers_for, conversation_id, "first")

    _send(client, team.alice, headers_for, conversation_id, "second")

    request = fake_llm.chat_requests[-1]
    assert request.messages == (
        UserMessage("first"),
        AssistantMessage(text="This is a fake answer."),
        UserMessage("second"),
    )
    assert f"- {team.project.id}: Apollo" in request.system
    assert "Alice (role: EMPLOYEE)" in request.system
    assert MEMBER_SCOPE in request.system


def test_an_admins_prompt_says_they_see_everything(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    _ask(client, team.admin, headers_for, "hi")

    system = fake_llm.chat_requests[-1].system
    assert ADMIN_SCOPE in system and MEMBER_SCOPE not in system


def test_conversations_are_private(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    conversation_id = _start(client, team.alice, headers_for)

    bob = headers_for(team.bob)
    assert client.get(f"{API}/chat/conversations", headers=bob).json() == []
    path = f"{API}/chat/conversations/{conversation_id}/messages"
    assert client.get(path, headers=bob).status_code == 404
    assert _send(client, team.bob, headers_for, conversation_id, "hi").status_code == 404


def test_ai_outage_returns_503_and_stores_nothing(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    app.dependency_overrides[get_llm] = UnconfiguredLLM
    conversation_id = _start(client, team.alice, headers_for)

    resp = _send(client, team.alice, headers_for, conversation_id, "hello")

    assert resp.status_code == 503
    assert resp.json()["code"] == "llm_unavailable"
    path = f"{API}/chat/conversations/{conversation_id}/messages"
    assert client.get(path, headers=headers_for(team.alice)).json() == []


def test_step_limit_ends_the_turn(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.chat_replies = [AssistantMessage(tool_calls=(ToolCall("get_my_tasks"),))]

    reply = _ask(client, team.alice, headers_for, "loop")

    assert reply["content"] == STEP_LIMIT_ANSWER
    assert len(fake_llm.chat_requests) == MAX_STEPS


# --- read tools ----------------------------------------------------------------------------------


def test_my_tasks_tool_returns_only_my_tasks(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    mine = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    make_task(team.project, team.manager, "Bob's task", assignee_id=team.bob.id)
    _script(fake_llm, ToolCall("get_my_tasks", {"status": ["TODO"]}))

    _ask(client, team.alice, headers_for, "what are my tasks?")

    [result] = _tool_results(fake_llm)
    assert [(t["id"], t["title"], t["assignee"]) for t in result["tasks"]] == [
        (mine.id, "Fix login", "you")
    ]


def test_project_tasks_tool_names_assignees(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    make_task(team.project, team.manager, "Deploy", assignee_id=team.bob.id)
    _script(fake_llm, ToolCall("get_project_tasks", {"project_id": team.project.id}))

    _ask(client, team.alice, headers_for, "what's going on in Apollo?")

    [result] = _tool_results(fake_llm)
    assert [(t["title"], t["assignee"]) for t in result["tasks"]] == [("Deploy", "Bob")]
    assert {"user_id": team.bob.id, "name": "Bob"} in result["members"]


def test_admin_can_ask_about_everyones_tasks(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
    make_project: Callable[..., Project],
) -> None:
    other = make_project(team.manager, members=[team.bob], name="Gemini")
    make_task(team.project, team.manager, "Deploy", assignee_id=team.bob.id)
    make_task(other, team.manager, "Dock", assignee_id=team.bob.id)
    make_task(other, team.manager, "Nobody's task")
    _script(
        fake_llm,
        ToolCall("list_people"),
        ToolCall("get_all_tasks", {"assignee_id": team.bob.id}),
        ToolCall("get_all_tasks", {"unassigned": True}),
    )

    _ask(client, team.admin, headers_for, "what is Bob doing, and what is unassigned?")

    people, bobs, unassigned = _tool_results(fake_llm)
    [bob] = [p for p in people["people"] if p["user_id"] == team.bob.id]
    assert (bob["name"], bob["projects"], bob["open_tasks"]) == ("Bob", ["Apollo", "Gemini"], 2)
    assert "email" not in bob
    assert {(t["title"], t["project"], t["assignee"]) for t in bobs["tasks"]} == {
        ("Deploy", "Apollo", "Bob"),
        ("Dock", "Gemini", "Bob"),
    }
    assert [t["title"] for t in unassigned["tasks"]] == ["Nobody's task"]


def test_all_tasks_reports_the_full_total_when_the_list_is_cut(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.ai.tools.TASK_RESULT_LIMIT", 1)
    make_task(team.project, team.manager, "One")
    make_task(team.project, team.manager, "Two")
    _script(fake_llm, ToolCall("get_all_tasks"))

    _ask(client, team.admin, headers_for, "list every task")

    [result] = _tool_results(fake_llm)
    assert (result["total"], result["shown"], len(result["tasks"])) == (2, 1, 1)


def test_company_answers_leave_out_archived_projects(
    client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    make_task(team.project, team.manager, "Deploy", assignee_id=team.bob.id)
    ProjectService(db, team.manager).archive(team.project.id)
    _script(fake_llm, ToolCall("list_people"), ToolCall("get_all_tasks"))

    _ask(client, team.admin, headers_for, "who is busy?")

    people, tasks = _tool_results(fake_llm)
    [bob] = [p for p in people["people"] if p["user_id"] == team.bob.id]
    assert (bob["projects"], bob["open_tasks"], tasks["total"]) == ([], 0, 0)


@pytest.mark.parametrize("person", ["alice", "manager"])
def test_company_tools_are_for_admins_only(
    client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    person: str,
) -> None:
    user = getattr(team, person)
    _script(fake_llm, ToolCall("list_people"), ToolCall("get_all_tasks"))

    _ask(client, user, headers_for, "what is everyone doing?")

    offered = {spec.name for spec in fake_llm.chat_requests[0].tools}
    assert offered.isdisjoint({"list_people", "get_all_tasks"})
    assert all("error" in result for result in _tool_results(fake_llm))
    with pytest.raises(PermissionDeniedError):
        CompanyService(db, user)


def test_project_metrics_tool(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    make_task(team.project, team.manager, "One")
    _script(fake_llm, ToolCall("get_project_metrics", {"project_id": team.project.id}))

    _ask(client, team.alice, headers_for, "how is Apollo doing?")

    [result] = _tool_results(fake_llm)
    assert (result["total"], result["todo"], result["completion_pct"]) == (1, 1, 0.0)


def test_project_report_tool(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    make_task(team.project, team.manager, "One")
    fake_llm.responses = ["Apollo is on track."]
    _script(fake_llm, ToolCall("generate_project_report", {"project_id": team.project.id}))

    _ask(client, team.manager, headers_for, "write me a status report for Apollo")

    [result] = _tool_results(fake_llm)
    assert result["narrative"] == "Apollo is on track."
    assert result["metrics"]["total"] == 1


def test_summarize_meeting_tool_saves_nothing(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM, db: Session
) -> None:
    fake_llm.responses = [
        '{"summary": "Quick sync.", "action_items": [{"title": "Fix login", "owner": "Bob"}]}'
    ]
    args = {"project_id": team.project.id, "title": "Sync", "notes": "Bob fixes login."}
    _script(fake_llm, ToolCall("summarize_meeting", args))

    _ask(client, team.alice, headers_for, "summarize these notes: Bob fixes login.")

    [result] = _tool_results(fake_llm)
    assert result["summary"] == "Quick sync."
    assert result["action_items"][0]["owner"] == "Bob"
    assert "Meetings page" in result["note"]
    assert db.scalar(select(func.count()).select_from(Meeting)) == 0
    assert db.scalar(select(func.count()).select_from(Task)) == 0


def test_tools_respect_project_access(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    _script(fake_llm, ToolCall("get_project_tasks", {"project_id": team.project.id}))

    _ask(client, team.outsider, headers_for, "show me Apollo")

    assert _tool_results(fake_llm) == [{"error": f"Project {team.project.id} not found"}]


def test_bad_tool_arguments_and_unknown_tools_are_reported_to_the_model(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    _script(fake_llm, ToolCall("get_project_tasks", {}), ToolCall("drop_database"))

    _ask(client, team.alice, headers_for, "do weird things")

    missing, unknown = _tool_results(fake_llm)
    assert missing["error"].startswith("Invalid arguments: project_id")
    assert unknown == {"error": "Unknown tool 'drop_database'"}


def test_document_search_sources_are_numbered_and_cited(
    kb_client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    upload = kb_client.post(
        f"{API}/projects/{team.project.id}/documents",
        files={"file": ("handbook.md", HANDBOOK)},
        headers=headers_for(team.manager),
    )
    assert upload.status_code == 202
    query = {"query": "deploy Kubernetes Friday Helm"}
    _script(
        fake_llm,
        ToolCall("search_project_documents", query),
        ToolCall("search_project_documents", query),
        answer="We deploy on Fridays [1].",
    )

    reply = _ask(kb_client, team.alice, headers_for, "how do we deploy?")

    first, repeat = _tool_results(fake_llm)
    assert first["sources"][0]["number"] == 1
    assert repeat["sources"][0]["number"] == 1  # the same chunk keeps its number
    [source] = reply["sources"]
    assert (source["number"], source["cited"], source["document_name"]) == (1, True, "handbook.md")


def test_document_search_with_no_match(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    _script(fake_llm, ToolCall("search_project_documents", {"query": "anything"}))

    reply = _ask(client, team.alice, headers_for, "what do the docs say?")

    assert _tool_results(fake_llm) == [{"sources": [], "note": "No relevant documents found."}]
    assert reply["sources"] == []


# --- write tools: confirm before write -----------------------------------------------------------


def _propose_blocking(
    client: TestClient, team: Team, headers: Headers, llm: FakeLLM, task: Task
) -> dict:
    args = {"task_id": task.id, "status": "BLOCKED", "note": "waiting on API keys"}
    _script(llm, ToolCall("update_task_status", args), answer="Please confirm the change.")
    reply = _ask(client, team.alice, headers, f"mark task {task.id} as blocked")
    [action] = reply["actions"]
    return action


def test_status_change_is_only_proposed_until_confirmed(
    client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)

    action = _propose_blocking(client, team, headers_for, fake_llm, task)

    assert action["status"] == "PENDING"
    assert action["summary"].startswith(f"Move task #{task.id} 'Fix login' from TODO to BLOCKED")
    db.refresh(task)
    assert task.status == TaskStatus.TODO

    resp = client.post(f"{API}/actions/{action['id']}/confirm", headers=headers_for(team.alice))

    assert resp.status_code == 200, resp.json()
    assert resp.json()["status"] == "CONFIRMED"
    db.refresh(task)
    assert task.status == TaskStatus.BLOCKED


def test_action_can_be_confirmed_only_once_and_only_by_its_owner(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    action = _propose_blocking(client, team, headers_for, fake_llm, task)
    confirm = f"{API}/actions/{action['id']}/confirm"

    assert client.post(confirm, headers=headers_for(team.manager)).status_code == 404
    assert client.post(confirm, headers=headers_for(team.alice)).status_code == 200
    second = client.post(confirm, headers=headers_for(team.alice))
    assert second.status_code == 409
    assert second.json()["detail"] == f"Action {action['id']} was already confirmed"


def test_rejected_action_changes_nothing(
    client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    action = _propose_blocking(client, team, headers_for, fake_llm, task)

    resp = client.post(f"{API}/actions/{action['id']}/reject", headers=headers_for(team.alice))

    assert resp.json()["status"] == "REJECTED"
    db.refresh(task)
    assert task.status == TaskStatus.TODO
    confirm = client.post(f"{API}/actions/{action['id']}/confirm", headers=headers_for(team.alice))
    assert confirm.status_code == 409


def test_stale_action_fails_on_confirm_and_stays_pending(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    action = _propose_blocking(client, team, headers_for, fake_llm, task)
    client.post(
        f"{API}/tasks/{task.id}/status",
        json={"status": "BLOCKED", "note": "done by hand"},
        headers=headers_for(team.alice),
    )

    resp = client.post(f"{API}/actions/{action['id']}/confirm", headers=headers_for(team.alice))

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Task is already BLOCKED"
    reject = client.post(f"{API}/actions/{action['id']}/reject", headers=headers_for(team.alice))
    assert reject.json()["status"] == "REJECTED"


def test_disallowed_proposals_are_refused_up_front(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    bobs = make_task(team.project, team.manager, "Bob's task", assignee_id=team.bob.id)
    mine = make_task(team.project, team.manager, "Mine", assignee_id=team.alice.id)
    _script(
        fake_llm,
        ToolCall("update_task_status", {"task_id": bobs.id, "status": "IN_PROGRESS"}),
        ToolCall("update_task_status", {"task_id": mine.id, "status": "BLOCKED"}),
        ToolCall("update_task_status", {"task_id": mine.id, "status": "COMPLETED"}),
    )

    reply = _ask(client, team.alice, headers_for, "change things")

    not_mine, no_note, bad_transition = _tool_results(fake_llm)
    assert not_mine["error"] == "Only the assignee or a project manager can update this task"
    assert "note explaining the blocker" in no_note["error"]
    assert bad_transition["error"] == "Cannot move a task from TODO to COMPLETED"
    assert reply["actions"] == []


def test_progress_note_is_saved_only_after_confirmation(
    client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    args = {"task_id": task.id, "content": "Found the root cause"}
    _script(fake_llm, ToolCall("add_task_update", args))
    [action] = _ask(client, team.alice, headers_for, "log progress")["actions"]
    notes = select(WorkUpdate).where(WorkUpdate.task_id == task.id)
    assert db.scalars(notes).all() == []

    client.post(f"{API}/actions/{action['id']}/confirm", headers=headers_for(team.alice))

    [note] = db.scalars(notes).all()
    assert (note.content, note.user_id) == ("Found the root cause", team.alice.id)


def test_actions_are_listed_with_their_message(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: Callable[..., Task],
) -> None:
    task = make_task(team.project, team.manager, "Fix login", assignee_id=team.alice.id)
    action = _propose_blocking(client, team, headers_for, fake_llm, task)
    client.post(f"{API}/actions/{action['id']}/confirm", headers=headers_for(team.alice))

    [conversation] = client.get(f"{API}/chat/conversations", headers=headers_for(team.alice)).json()
    path = f"{API}/chat/conversations/{conversation['id']}/messages"
    question, answer = client.get(path, headers=headers_for(team.alice)).json()

    assert question["actions"] == []
    assert [(a["id"], a["status"]) for a in answer["actions"]] == [(action["id"], "CONFIRMED")]


# --- real Gemini (RUN_LIVE_TESTS=1 and GEMINI_API_KEY) -------------------------------------------


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="needs GEMINI_API_KEY")
def test_real_gemini_reads_tasks_and_proposes_a_change(
    client: TestClient, team: Team, headers_for: Headers, make_task: Callable[..., Task]
) -> None:
    app.dependency_overrides[get_llm] = real_gemini
    task = make_task(team.project, team.manager, "Fix the login page", assignee_id=team.alice.id)
    conversation_id = _start(client, team.alice, headers_for)

    listed = _send(client, team.alice, headers_for, conversation_id, "What are my tasks?")
    proposed = _send(
        client, team.alice, headers_for, conversation_id, f"Mark task {task.id} as in progress"
    )

    assert listed.status_code == 200, listed.json()
    assert "login" in listed.json()["content"].lower()
    assert proposed.status_code == 200, proposed.json()
    [action] = proposed.json()["actions"]
    assert (action["status"], action["payload"]["status"]) == ("PENDING", "IN_PROGRESS")


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="needs GEMINI_API_KEY")
def test_real_gemini_tells_an_admin_what_someone_is_working_on(
    client: TestClient, team: Team, headers_for: Headers, make_task: Callable[..., Task]
) -> None:
    app.dependency_overrides[get_llm] = real_gemini
    make_task(team.project, team.manager, "Fix the login page", assignee_id=team.bob.id)

    reply = _ask(client, team.admin, headers_for, "Which tasks does Bob have?")

    assert "login" in reply["content"].lower()
