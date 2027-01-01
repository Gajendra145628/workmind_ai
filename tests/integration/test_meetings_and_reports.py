"""Meeting notes → reviewed action items → tasks; project reports; daily stand-ups."""

import json
import os
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.llm import FakeLLM, ResponseFormat, UnconfiguredLLM
from app.ai.runtime import get_llm
from app.core import clock
from app.main import app
from app.models.meeting import Meeting
from app.models.task import Task, TaskStatus
from app.models.user import User
from app.schemas.task import StatusChange, WorkUpdateCreate
from app.services.task_service import TaskService
from app.services.work_update_service import WorkUpdateService
from tests.conftest import Team, real_gemini

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]
MakeTask = Callable[..., Task]
NOTES = "Alice will draft the API spec. Bob to fix the login bug. Someone should update docs."


@pytest.fixture
def fake_llm() -> FakeLLM:
    llm = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: llm
    return llm


def _analysis(*items: dict[str, Any]) -> str:
    return json.dumps(
        {
            "summary": "Planning for the next sprint.",
            "decisions": ["Ship v1 in January"],
            "action_items": list(items),
            "risks": ["The login bug may slip"],
            "open_questions": ["Who owns the docs?"],
        }
    )


def _item(title: str, owner: str | None = None, due: date | None = None) -> dict[str, Any]:
    return {
        "title": title,
        "owner": owner,
        "due_date": due.isoformat() if due else None,
        "evidence": f"Notes about {title}",
    }


def _submit(client: TestClient, team: Team, user: User, headers: Headers) -> dict[str, Any]:
    resp = client.post(
        f"{API}/projects/{team.project.id}/meetings",
        json={"title": "Sprint planning", "notes": NOTES},
        headers=headers(user),
    )
    assert resp.status_code == 201, resp.json()
    return resp.json()


def _review(
    client: TestClient, user: User, headers: Headers, meeting: dict, verb: str, ids: list[int]
):
    return client.post(
        f"{API}/meetings/{meeting['id']}/{verb}", json={"item_ids": ids}, headers=headers(user)
    )


def _three_items(fake_llm: FakeLLM) -> date:
    due = clock.today() + timedelta(days=10)
    fake_llm.responses = [
        _analysis(
            _item("Draft the API spec", "Alice", due),
            _item("Fix the login bug", "Bob"),
            _item("Update the docs"),
        )
    ]
    return due


def _task_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Task)) or 0


# --- submitting notes ----------------------------------------------------------------------------


def test_notes_are_analyzed_and_stored_as_proposals(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM, db: Session
) -> None:
    due = _three_items(fake_llm)
    meeting = _submit(client, team, team.manager, headers_for)

    assert meeting["summary"] == "Planning for the next sprint."
    assert meeting["decisions"] == ["Ship v1 in January"]
    assert meeting["risks"] and meeting["open_questions"]
    spec, bug, docs = meeting["action_items"]
    assert (spec["owner_id"], spec["due_date"]) == (team.alice.id, due.isoformat())
    assert (bug["owner_text"], bug["owner_id"]) == ("Bob", team.bob.id)
    assert docs["owner_id"] is None
    assert {item["status"] for item in meeting["action_items"]} == {"PROPOSED"}
    assert _task_count(db) == 0  # nothing becomes a task without review

    request = fake_llm.requests[0]
    assert request.response_format == ResponseFormat.JSON
    assert NOTES in request.prompt and "Alice" in request.prompt


def test_unusable_ai_output_or_outage_stores_nothing(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM, db: Session
) -> None:
    url = f"{API}/projects/{team.project.id}/meetings"
    body = {"title": "Sync", "notes": NOTES}
    fake_llm.responses = ['{"decisions": []}']  # no summary
    resp = client.post(url, json=body, headers=headers_for(team.manager))
    assert (resp.status_code, resp.json()["code"]) == (502, "llm_bad_output")

    app.dependency_overrides[get_llm] = UnconfiguredLLM
    assert client.post(url, json=body, headers=headers_for(team.manager)).status_code == 503
    assert db.scalar(select(func.count()).select_from(Meeting)) == 0


def test_meetings_are_visible_to_members_only(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.responses = [_analysis()]
    meeting = _submit(client, team, team.alice, headers_for)
    listed = client.get(f"{API}/projects/{team.project.id}/meetings", headers=headers_for(team.bob))
    assert [m["id"] for m in listed.json()] == [meeting["id"]]
    url = f"{API}/meetings/{meeting['id']}"
    assert client.get(url, headers=headers_for(team.bob)).status_code == 200
    assert client.get(url, headers=headers_for(team.outsider)).status_code == 404


# --- review ---------------------------------------------------------------------------------------


def test_confirming_two_of_three_creates_exactly_two_tasks(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM, db: Session
) -> None:
    due = _three_items(fake_llm)
    meeting = _submit(client, team, team.manager, headers_for)
    spec, bug, docs = (item["id"] for item in meeting["action_items"])

    resp = _review(client, team.manager, headers_for, meeting, "confirm", [spec, bug])
    assert resp.status_code == 200, resp.json()
    statuses = [item["status"] for item in resp.json()["action_items"]]
    assert statuses == ["CONFIRMED", "CONFIRMED", "PROPOSED"]
    assert _task_count(db) == 2

    task = db.get(Task, resp.json()["action_items"][0]["task_id"])
    assert task is not None
    assert (task.title, task.assignee_id, task.due_date) == (
        "Draft the API spec",
        team.alice.id,
        due,
    )
    assert 'From the meeting "Sprint planning"' in task.description
    assert "Notes about Draft the API spec" in task.description

    resp = _review(client, team.manager, headers_for, meeting, "reject", [docs])
    assert resp.json()["action_items"][2]["status"] == "REJECTED"
    assert _task_count(db) == 2


def test_confirm_is_all_or_nothing(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM, db: Session
) -> None:
    fake_llm.responses = [
        _analysis(_item("Fine"), _item("Too late", due=clock.today() - timedelta(days=1)))
    ]
    meeting = _submit(client, team, team.manager, headers_for)
    ids = [item["id"] for item in meeting["action_items"]]

    resp = _review(client, team.manager, headers_for, meeting, "confirm", ids)
    assert resp.status_code == 422 and "past" in resp.json()["detail"]
    assert _task_count(db) == 0
    fresh = client.get(f"{API}/meetings/{meeting['id']}", headers=headers_for(team.manager))
    assert {item["status"] for item in fresh.json()["action_items"]} == {"PROPOSED"}

    edit_url = f"{API}/meetings/{meeting['id']}/action-items/{ids[1]}"
    edited = client.patch(edit_url, json={"due_date": None}, headers=headers_for(team.manager))
    assert edited.status_code == 200
    assert _review(client, team.manager, headers_for, meeting, "confirm", ids).status_code == 200
    assert _task_count(db) == 2


def test_items_are_reviewed_once(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.responses = [_analysis(_item("Only one"))]
    meeting = _submit(client, team, team.manager, headers_for)
    [item_id] = [item["id"] for item in meeting["action_items"]]
    assert (
        _review(client, team.manager, headers_for, meeting, "confirm", [item_id]).status_code == 200
    )

    again = _review(client, team.manager, headers_for, meeting, "reject", [item_id])
    assert again.status_code == 409 and "already confirmed" in again.json()["detail"]
    missing = _review(client, team.manager, headers_for, meeting, "confirm", [item_id + 999])
    assert missing.status_code == 404


def test_only_the_author_or_a_manager_reviews(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.responses = [_analysis(_item("Mine"), _item("Also mine"))]
    meeting = _submit(client, team, team.alice, headers_for)
    first, second = (item["id"] for item in meeting["action_items"])

    assert _review(client, team.bob, headers_for, meeting, "reject", [first]).status_code == 403
    outsider = _review(client, team.outsider, headers_for, meeting, "reject", [first])
    assert outsider.status_code == 404
    assert _review(client, team.alice, headers_for, meeting, "reject", [first]).status_code == 200
    assert (
        _review(client, team.manager, headers_for, meeting, "reject", [second]).status_code == 200
    )


def test_employee_author_cannot_assign_tasks_to_others(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.responses = [_analysis(_item("Fix the login bug", "Bob"))]
    meeting = _submit(client, team, team.alice, headers_for)
    [item_id] = [item["id"] for item in meeting["action_items"]]

    denied = _review(client, team.alice, headers_for, meeting, "confirm", [item_id])
    assert denied.status_code == 403

    edit_url = f"{API}/meetings/{meeting['id']}/action-items/{item_id}"
    take_it = client.patch(
        edit_url, json={"owner_id": team.alice.id}, headers=headers_for(team.alice)
    )
    assert take_it.json()["action_items"][0]["owner_id"] == team.alice.id
    assert (
        _review(client, team.alice, headers_for, meeting, "confirm", [item_id]).status_code == 200
    )


def test_edited_owner_must_be_an_active_member(
    client: TestClient, team: Team, headers_for: Headers, fake_llm: FakeLLM
) -> None:
    fake_llm.responses = [_analysis(_item("Something"))]
    meeting = _submit(client, team, team.manager, headers_for)
    url = f"{API}/meetings/{meeting['id']}/action-items/{meeting['action_items'][0]['id']}"
    resp = client.patch(url, json={"owner_id": team.outsider.id}, headers=headers_for(team.manager))
    assert resp.status_code == 422
    resp = client.patch(url, json={"title": None}, headers=headers_for(team.manager))
    assert resp.status_code == 422


# --- project report -------------------------------------------------------------------------------


def test_report_numbers_come_from_the_database(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: MakeTask,
    db: Session,
) -> None:
    make_task(team.project, team.manager, title="Open")
    stuck = make_task(team.project, team.manager, title="Stuck")
    TaskService(db, team.manager).change_status(
        stuck.id, StatusChange(status=TaskStatus.BLOCKED, note="waiting on legal")
    )
    WorkUpdateService(db, team.alice).add(team.project.id, WorkUpdateCreate(content="Did a thing"))
    fake_llm.responses = ["All good, mostly."]

    resp = client.post(f"{API}/projects/{team.project.id}/report", headers=headers_for(team.bob))
    assert resp.status_code == 200, resp.json()
    report = resp.json()
    assert report["narrative"] == "All good, mostly."
    assert (report["metrics"]["total"], report["metrics"]["blocked"]) == (2, 1)
    prompt = fake_llm.requests[0].prompt
    assert "2 tasks in total" in prompt and "1 blocked" in prompt
    assert f"#{stuck.id} Stuck" in prompt and "Alice: Did a thing" in prompt


def test_report_keeps_the_numbers_when_the_ai_is_down(
    client: TestClient, team: Team, headers_for: Headers, make_task: MakeTask
) -> None:
    make_task(team.project, team.manager)
    app.dependency_overrides[get_llm] = UnconfiguredLLM
    url = f"{API}/projects/{team.project.id}/report"
    resp = client.post(url, headers=headers_for(team.manager))
    assert resp.status_code == 200
    assert resp.json()["narrative"] is None
    assert "GEMINI_API_KEY" in resp.json()["narrative_error"]
    assert resp.json()["metrics"]["total"] == 1
    assert client.post(url, headers=headers_for(team.outsider)).status_code == 404


# --- stand-ups --------------------------------------------------------------------------------


def _alices_day(team: Team, make_task: MakeTask, db: Session) -> dict[str, Task]:
    tasks = {
        name: make_task(team.project, team.manager, title=name, assignee_id=team.alice.id)
        for name in ("Finished", "Doing", "Stuck", "Untouched")
    }
    alice = TaskService(db, team.alice)
    for name, steps in {
        "Finished": [TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED],
        "Doing": [TaskStatus.IN_PROGRESS],
    }.items():
        for step in steps:
            alice.change_status(tasks[name].id, StatusChange(status=step))
    alice.change_status(
        tasks["Stuck"].id, StatusChange(status=TaskStatus.BLOCKED, note="no access")
    )
    WorkUpdateService(db, team.alice).add(
        team.project.id, WorkUpdateCreate(content="Paired with Bob")
    )
    make_task(team.project, team.manager, title="Bob's", assignee_id=team.bob.id)
    return tasks


def test_standup_draft_is_built_from_my_own_activity(
    client: TestClient,
    team: Team,
    headers_for: Headers,
    fake_llm: FakeLLM,
    make_task: MakeTask,
    db: Session,
) -> None:
    tasks = _alices_day(team, make_task, db)
    fake_llm.responses = ["Yesterday I finished things."]

    resp = client.post(f"{API}/me/standup/draft", headers=headers_for(team.alice))
    assert resp.status_code == 200, resp.json()
    draft = resp.json()
    assert (draft["draft"], draft["ai_generated"]) == ("Yesterday I finished things.", True)
    assert draft["standup_date"] == clock.today().isoformat()
    facts = draft["facts"]
    assert [t["id"] for t in facts["completed"]] == [tasks["Finished"].id]
    assert [t["id"] for t in facts["in_progress"]] == [tasks["Doing"].id]
    assert [t["id"] for t in facts["blocked"]] == [tasks["Stuck"].id]
    assert [u["content"] for u in facts["work_updates"]] == ["Paired with Bob"]
    assert facts["blocked"][0]["status_note"] == "no access"
    assert facts["in_progress"][0]["project"] == "Apollo"
    assert [t["title"] for t in facts["up_next"]] == ["Untouched"]
    assert "Bob's" not in fake_llm.requests[0].prompt


def test_standup_draft_works_without_ai(
    client: TestClient, team: Team, headers_for: Headers, make_task: MakeTask, db: Session
) -> None:
    _alices_day(team, make_task, db)
    app.dependency_overrides[get_llm] = UnconfiguredLLM
    resp = client.post(f"{API}/me/standup/draft", headers=headers_for(team.alice))
    assert resp.status_code == 200
    assert resp.json()["ai_generated"] is False
    assert "I finished Finished in Apollo." in resp.json()["draft"]
    assert "Stuck: no access" in resp.json()["draft"]


def test_saving_a_standup_twice_a_day_replaces_it(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/me/standup"
    first = client.post(url, json={"content": "v1"}, headers=headers_for(team.alice))
    second = client.post(url, json={"content": "v2"}, headers=headers_for(team.alice))
    assert first.status_code == second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    client.post(url, json={"content": "bob's"}, headers=headers_for(team.bob))

    mine = client.get(f"{API}/me/standups", headers=headers_for(team.alice)).json()
    assert [(s["content"], s["standup_date"]) for s in mine] == [("v2", clock.today().isoformat())]
    assert (
        client.post(url, json={"content": ""}, headers=headers_for(team.alice)).status_code == 422
    )


# --- real Gemini (RUN_LIVE_TESTS=1 and GEMINI_API_KEY) -------------------------------------------


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("GEMINI_API_KEY"), reason="needs GEMINI_API_KEY")
def test_real_gemini_extracts_action_items_and_writes_a_report(
    client: TestClient, team: Team, headers_for: Headers, make_task: MakeTask
) -> None:
    app.dependency_overrides[get_llm] = real_gemini
    meeting = _submit(client, team, team.manager, headers_for)
    owners = {item["owner_id"] for item in meeting["action_items"]}
    assert meeting["summary"] and len(meeting["action_items"]) >= 2
    assert {team.alice.id, team.bob.id} <= owners

    make_task(team.project, team.manager, "Fix the login page")
    report = client.post(
        f"{API}/projects/{team.project.id}/report", headers=headers_for(team.manager)
    ).json()
    assert report["narrative"], report
