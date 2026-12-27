"""Whole flows through the running app, the way a team uses it."""

import json
from dataclasses import dataclass

import pytest
from streamlit.testing.v1 import AppTest

from app.ai.messages import AssistantMessage, ToolCall, ToolResultMessage
from tests.e2e.conftest import LiveApp, wait_until
from tests.ui.fakes import TIMEOUT_SECONDS, UI_DIR
from ui.api_client import ApiError, WorkMindClient
from ui.session import CLIENT_KEY, USER_KEY

HANDBOOK = b"# Releases\nReleases go out on Tuesday. Never release on a Friday.\n"


@dataclass
class Team:
    """A project led by Maya with Arun in it; Olly has an account but isn't in the project."""

    maya: WorkMindClient
    arun: WorkMindClient
    olly: WorkMindClient
    project_id: int


@pytest.fixture
def team(live: LiveApp) -> Team:
    admin = live.create_admin()
    maya, arun, olly = (live.sign_up(name) for name in ("Maya Rao", "Arun Das", "Olly Berg"))
    admin.update_user(maya.me()["id"], {"role": "PROJECT_MANAGER"})
    project = maya.create_project({"name": "Apollo"})
    maya.add_member(project["id"], arun.me()["id"], "MEMBER")
    return Team(maya, arun, olly, project["id"])


def _give_arun_a_task(team: Team, title: str) -> int:
    fields = {"title": title, "assignee_id": team.arun.me()["id"], "priority": "HIGH"}
    return team.maya.create_task(team.project_id, fields)["id"]


def _script_tool_call(live: LiveApp, call: ToolCall, answer: str) -> None:
    live.llm.chat_requests.clear()
    live.llm.chat_replies = [AssistantMessage(tool_calls=(call,)), AssistantMessage(text=answer)]


def _ask(person: WorkMindClient, question: str) -> dict:
    return person.send_message(person.start_conversation()["id"], question)


def test_a_task_goes_from_assigned_to_done_with_the_assistant(live: LiveApp, team: Team) -> None:
    task_id = _give_arun_a_task(team, "Fix the login page")
    start_it = ToolCall("update_task_status", {"task_id": task_id, "status": "IN_PROGRESS"})
    _script_tool_call(live, start_it, "Press Confirm to start it.")

    [proposal] = _ask(team.arun, "Start my login task")["actions"]
    assert team.maya.get_task(task_id)["status"] == "TODO"  # proposed, not done

    team.arun.confirm_action(proposal["id"])
    assert team.maya.get_task(task_id)["status"] == "IN_PROGRESS"

    team.arun.change_task_status(task_id, "COMPLETED", "Login works again")
    metrics = team.maya.project_metrics(team.project_id)
    assert (metrics["completed"], metrics["completion_pct"]) == (1, 100.0)
    assert len(team.maya.task_history(task_id)) == 3


def test_a_document_answers_questions_for_the_team_only(live: LiveApp, team: Team) -> None:
    team.maya.upload_document(team.project_id, "handbook.md", HANDBOOK)
    wait_until(
        lambda: team.arun.list_documents(team.project_id)[0]["status"] == "READY",
        "the document to be indexed",
    )
    search = ToolCall("search_project_documents", {"query": "When do releases go out?"})

    _script_tool_call(live, search, "On Tuesday [1].")
    [source] = _ask(team.arun, "When do we release?")["sources"]
    assert (source["document_name"], source["cited"]) == ("handbook.md", True)
    assert "Tuesday" in _what_the_model_was_told(live)

    _script_tool_call(live, search, "I couldn't find that.")
    assert _ask(team.olly, "When do we release?")["sources"] == []
    assert "Tuesday" not in _what_the_model_was_told(live)
    with pytest.raises(ApiError) as refused:
        team.olly.list_documents(team.project_id)
    assert refused.value.status_code == 404


def _what_the_model_was_told(live: LiveApp) -> str:
    messages = live.llm.chat_requests[-1].messages
    results = [message.result for message in messages if isinstance(message, ToolResultMessage)]
    assert results, "the assistant never ran its tool"
    return json.dumps(results)


def test_meeting_notes_become_tasks_and_show_up_in_the_report(live: LiveApp, team: Team) -> None:
    items = [{"title": "Write the tests", "owner": "Arun"}, {"title": "Order lunch"}]
    analysis = json.dumps({"summary": "Planning.", "action_items": items})
    live.llm.responses = [analysis, "One task is open."]

    meeting = team.maya.submit_meeting(team.project_id, "Planning", "Arun writes the tests.")
    assert team.arun.my_tasks() == []  # nothing happens before the review
    tests, lunch = (item["id"] for item in meeting["action_items"])
    team.maya.confirm_action_items(meeting["id"], [tests])
    team.maya.reject_action_items(meeting["id"], [lunch])

    assert [task["title"] for task in team.arun.my_tasks()] == ["Write the tests"]
    report = team.maya.project_report(team.project_id)
    assert (report["metrics"]["total"], report["narrative"]) == (1, "One task is open.")


def test_a_click_on_the_tasks_page_is_seen_by_the_manager(team: Team) -> None:
    task_id = _give_arun_a_task(team, "Fix the login page")
    page = AppTest.from_file(str(UI_DIR / "screens" / "tasks.py"), default_timeout=TIMEOUT_SECONDS)
    page.session_state[CLIENT_KEY] = team.arun
    page.session_state[USER_KEY] = team.arun.me()
    page.run()

    page.button(key=f"next_{task_id}").click().run()

    assert not page.exception
    assert team.maya.get_task(task_id)["status"] == "IN_PROGRESS"
