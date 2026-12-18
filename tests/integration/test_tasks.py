from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.models.audit import AuditLog
from app.models.task import Task, TaskPriority, TaskStatus
from app.models.user import User
from tests.conftest import Team

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]
MakeTask = Callable[..., Task]


def _tasks_url(team: Team) -> str:
    return f"{API}/projects/{team.project.id}/tasks"


def _set_due_date(db: Session, task: Task, days_from_today: int) -> None:
    """Bypass the 'not in the past' API rule to set up overdue scenarios."""
    task.due_date = clock.today() + timedelta(days=days_from_today)
    db.commit()


# --- create -------------------------------------------------------------------------------------


def test_employee_can_create_task_for_themselves_only(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    headers = headers_for(team.alice)
    own = {"title": "Fix login bug", "assignee_id": team.alice.id}
    other = {"title": "Fix login bug", "assignee_id": team.bob.id}
    resp = client.post(_tasks_url(team), json=own, headers=headers)
    assert resp.status_code == 201
    assert resp.json()["status"] == "TODO" and resp.json()["priority"] == "MEDIUM"
    assert client.post(_tasks_url(team), json=other, headers=headers).status_code == 403


def test_manager_assigns_to_members_only(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    headers = headers_for(team.manager)
    ok = client.post(
        _tasks_url(team), json={"title": "A", "assignee_id": team.bob.id}, headers=headers
    )
    assert ok.status_code == 201
    bad = {"title": "A", "assignee_id": team.outsider.id}
    assert client.post(_tasks_url(team), json=bad, headers=headers).status_code == 422


def test_due_date_cannot_be_in_the_past(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    yesterday = (clock.today() - timedelta(days=1)).isoformat()
    resp = client.post(
        _tasks_url(team),
        json={"title": "A", "due_date": yesterday},
        headers=headers_for(team.manager),
    )
    assert resp.status_code == 422


def test_outsider_cannot_see_or_create_tasks(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager)
    headers = headers_for(team.outsider)
    assert client.get(f"{API}/tasks/{task.id}", headers=headers).status_code == 404
    assert client.get(_tasks_url(team), headers=headers).status_code == 404
    assert client.post(_tasks_url(team), json={"title": "x"}, headers=headers).status_code == 404


def test_create_records_initial_history_and_audit(
    client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    task_id = client.post(
        _tasks_url(team), json={"title": "A"}, headers=headers_for(team.manager)
    ).json()["id"]
    history = client.get(f"{API}/tasks/{task_id}/history", headers=headers_for(team.alice)).json()
    assert [(h["from_status"], h["to_status"]) for h in history] == [(None, "TODO")]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "task.created"))


# --- status changes -----------------------------------------------------------------------------


def _change(client: TestClient, task: Task, user: User, headers_for: Headers, **body: str):
    return client.post(f"{API}/tasks/{task.id}/status", json=body, headers=headers_for(user))


def test_assignee_walks_task_through_lifecycle(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    steps = [
        {"status": "IN_PROGRESS"},
        {"status": "BLOCKED", "note": "Waiting for API keys"},
        {"status": "IN_PROGRESS"},
        {"status": "COMPLETED"},
    ]
    for step in steps:
        resp = _change(client, task, team.alice, headers_for, **step)
        assert resp.status_code == 200, (step, resp.json())
    assert resp.json()["completed_at"] is not None

    history = client.get(f"{API}/tasks/{task.id}/history", headers=headers_for(team.alice)).json()
    assert [h["to_status"] for h in history] == [
        "TODO",
        "IN_PROGRESS",
        "BLOCKED",
        "IN_PROGRESS",
        "COMPLETED",
    ]
    assert history[2]["note"] == "Waiting for API keys"


def test_reopen_clears_completed_at(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    for status in ("IN_PROGRESS", "COMPLETED", "IN_PROGRESS"):
        resp = _change(client, task, team.alice, headers_for, status=status)
    assert resp.json()["status"] == "IN_PROGRESS" and resp.json()["completed_at"] is None


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"status": "COMPLETED"}, 409),  # TODO -> COMPLETED is not allowed
        ({"status": "TODO"}, 409),  # already TODO
        ({"status": "BLOCKED"}, 422),  # missing note
        ({"status": "DONE"}, 422),  # unknown status
    ],
)
def test_invalid_status_changes(
    client: TestClient,
    team: Team,
    make_task: MakeTask,
    headers_for: Headers,
    body: dict,
    expected: int,
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    assert _change(client, task, team.alice, headers_for, **body).status_code == expected


def test_only_assignee_or_manager_changes_status(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    assert _change(client, task, team.bob, headers_for, status="IN_PROGRESS").status_code == 403
    assert _change(client, task, team.manager, headers_for, status="IN_PROGRESS").status_code == 200
    assert _change(client, task, team.admin, headers_for, status="TODO").status_code == 200


def test_status_change_is_audited(
    client: TestClient, db: Session, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    _change(client, task, team.alice, headers_for, status="IN_PROGRESS")
    audit = db.scalar(select(AuditLog).where(AuditLog.action == "task.status_changed"))
    assert audit is not None and audit.actor_id == team.alice.id
    assert audit.details["from"] == "TODO" and audit.details["to"] == "IN_PROGRESS"


# --- edit / archive -----------------------------------------------------------------------------


def test_only_managers_edit_task_fields(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    url = f"{API}/tasks/{task.id}"
    assert (
        client.patch(url, json={"priority": "HIGH"}, headers=headers_for(team.alice)).status_code
        == 403
    )

    resp = client.patch(
        url, json={"priority": "URGENT", "assignee_id": None}, headers=headers_for(team.manager)
    )
    assert resp.status_code == 200
    assert resp.json()["priority"] == "URGENT" and resp.json()["assignee_id"] is None
    assert (
        client.patch(url, json={"title": None}, headers=headers_for(team.manager)).status_code
        == 422
    )


def test_archived_task_is_read_only_and_hidden(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    headers = headers_for(team.manager)
    assert client.post(f"{API}/tasks/{task.id}/archive", headers=headers).status_code == 200
    assert _change(client, task, team.alice, headers_for, status="IN_PROGRESS").status_code == 422
    assert client.get(_tasks_url(team), headers=headers).json() == []
    with_archived = client.get(f"{_tasks_url(team)}?include_archived=true", headers=headers).json()
    assert [t["id"] for t in with_archived] == [task.id]


# --- listing and filters ------------------------------------------------------------------------


def _ids(client: TestClient, url: str, user: User, headers_for: Headers) -> set[int]:
    resp = client.get(url, headers=headers_for(user))
    assert resp.status_code == 200, resp.json()
    return {t["id"] for t in resp.json()}


def test_filters(
    client: TestClient, db: Session, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    pm = team.manager
    urgent = make_task(team.project, pm, priority=TaskPriority.URGENT, assignee_id=team.alice.id)
    blocked = make_task(team.project, pm, assignee_id=team.bob.id)
    late = make_task(team.project, pm, assignee_id=team.bob.id)
    blocked.status = TaskStatus.BLOCKED
    _set_due_date(db, late, -2)
    _set_due_date(db, urgent, 10)
    url = _tasks_url(team)

    assert _ids(client, f"{url}?priority=URGENT", pm, headers_for) == {urgent.id}
    assert _ids(client, f"{url}?status=BLOCKED&status=TODO", pm, headers_for) == {
        urgent.id,
        blocked.id,
        late.id,
    }
    assert _ids(client, f"{url}?status=BLOCKED", pm, headers_for) == {blocked.id}
    assert _ids(client, f"{url}?assignee_id={team.bob.id}", pm, headers_for) == {
        blocked.id,
        late.id,
    }
    assert _ids(client, f"{url}?overdue=true", pm, headers_for) == {late.id}
    due_after = (clock.today() + timedelta(days=5)).isoformat()
    assert _ids(client, f"{url}?due_after={due_after}", pm, headers_for) == {urgent.id}
    assert len(_ids(client, f"{url}?limit=2", pm, headers_for)) == 2


def test_task_read_reports_overdue(
    client: TestClient, db: Session, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager)
    _set_due_date(db, task, -1)
    assert client.get(f"{API}/tasks/{task.id}", headers=headers_for(team.alice)).json()[
        "is_overdue"
    ]


def test_my_tasks_lists_only_my_assignments(
    client: TestClient,
    team: Team,
    make_project: Callable[..., object],
    make_task: MakeTask,
    headers_for: Headers,
) -> None:
    mine = make_task(team.project, team.manager, assignee_id=team.alice.id)
    make_task(team.project, team.manager, assignee_id=team.bob.id)
    other_project = make_project(team.manager, members=[team.alice], name="Gemini")
    mine_elsewhere = make_task(other_project, team.manager, assignee_id=team.alice.id)
    # A rogue assignee_id in the query must not let Alice see Bob's tasks.
    url = f"{API}/me/tasks?assignee_id={team.bob.id}"
    assert _ids(client, url, team.alice, headers_for) == {mine.id, mine_elsewhere.id}
