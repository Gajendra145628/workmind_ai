from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import clock
from app.models.task import Task, TaskStatus
from app.models.user import User
from tests.conftest import Team

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]
MakeTask = Callable[..., Task]


# --- work updates -------------------------------------------------------------------------------


def test_member_posts_project_level_update(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}/work-updates"
    resp = client.post(
        url, json={"content": "Reviewed the API draft"}, headers=headers_for(team.bob)
    )
    assert resp.status_code == 201
    assert resp.json()["user_id"] == team.bob.id and resp.json()["task_id"] is None


def test_task_update_requires_assignee_or_manager(
    client: TestClient, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    task = make_task(team.project, team.manager, assignee_id=team.alice.id)
    url = f"{API}/projects/{team.project.id}/work-updates"
    body = {"content": "Half done", "task_id": task.id}
    assert client.post(url, json=body, headers=headers_for(team.bob)).status_code == 403
    assert client.post(url, json=body, headers=headers_for(team.alice)).status_code == 201


def test_task_update_must_match_project(
    client: TestClient,
    team: Team,
    make_project: Callable[..., object],
    make_task: MakeTask,
    headers_for: Headers,
) -> None:
    other = make_project(team.manager, name="Other")
    foreign_task = make_task(other, team.manager)
    url = f"{API}/projects/{team.project.id}/work-updates"
    body = {"content": "x", "task_id": foreign_task.id}
    assert client.post(url, json=body, headers=headers_for(team.manager)).status_code == 422


def test_list_updates_filters_by_user_and_hides_from_outsiders(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}/work-updates"
    client.post(url, json={"content": "alice 1"}, headers=headers_for(team.alice))
    client.post(url, json={"content": "bob 1"}, headers=headers_for(team.bob))
    client.post(url, json={"content": "alice 2"}, headers=headers_for(team.alice))

    resp = client.get(f"{url}?user_id={team.alice.id}", headers=headers_for(team.manager))
    assert [u["content"] for u in resp.json()] == ["alice 2", "alice 1"]  # newest first
    assert client.get(url, headers=headers_for(team.outsider)).status_code == 404


# --- metrics ------------------------------------------------------------------------------------


def _build_portfolio(db: Session, team: Team, make_task: MakeTask) -> dict[str, Task]:
    """5 active tasks + 1 archived: 1 todo-overdue, 1 todo-due-soon, 1 in progress,
    1 blocked, 1 completed (overdue date, but completed so not overdue)."""
    pm, today = team.manager, clock.today()
    tasks = {
        name: make_task(team.project, pm, title=name)
        for name in ("late", "soon", "doing", "stuck", "done", "archived")
    }
    tasks["late"].due_date = today - timedelta(days=3)
    tasks["soon"].due_date = today + timedelta(days=2)
    tasks["doing"].status = TaskStatus.IN_PROGRESS
    tasks["stuck"].status = TaskStatus.BLOCKED
    tasks["done"].status = TaskStatus.COMPLETED
    tasks["done"].due_date = today - timedelta(days=5)
    tasks["archived"].archived_at = clock.now()
    tasks["archived"].due_date = today - timedelta(days=1)
    db.commit()
    return tasks


def test_project_metrics_are_computed_from_task_records(
    client: TestClient, db: Session, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    tasks = _build_portfolio(db, team, make_task)
    resp = client.get(f"{API}/projects/{team.project.id}/metrics", headers=headers_for(team.alice))
    assert resp.status_code == 200
    metrics = resp.json()

    counts = {k: metrics[k] for k in ("total", "todo", "in_progress", "blocked", "completed")}
    assert counts == {"total": 5, "todo": 2, "in_progress": 1, "blocked": 1, "completed": 1}
    assert metrics["overdue"] == 1 and metrics["due_soon"] == 1
    assert metrics["completion_pct"] == 20.0
    assert [t["id"] for t in metrics["overdue_tasks"]] == [tasks["late"].id]
    assert [t["id"] for t in metrics["due_soon_tasks"]] == [tasks["soon"].id]
    assert [t["id"] for t in metrics["blocked_tasks"]] == [tasks["stuck"].id]


def test_metrics_for_empty_project(client: TestClient, team: Team, headers_for: Headers) -> None:
    metrics = client.get(
        f"{API}/projects/{team.project.id}/metrics", headers=headers_for(team.manager)
    ).json()
    assert metrics["total"] == 0 and metrics["completion_pct"] == 0.0


def test_metrics_hidden_from_outsiders(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}/metrics"
    assert client.get(url, headers=headers_for(team.outsider)).status_code == 404


# --- dashboard ----------------------------------------------------------------------------------


def test_dashboard_summarises_my_work(
    client: TestClient, db: Session, team: Team, make_task: MakeTask, headers_for: Headers
) -> None:
    pm = team.manager
    late = make_task(team.project, pm, assignee_id=team.alice.id)
    make_task(team.project, pm, assignee_id=team.alice.id)
    make_task(team.project, pm, assignee_id=team.bob.id)  # not Alice's
    late.due_date = clock.today() - timedelta(days=1)
    db.commit()
    client.post(
        f"{API}/projects/{team.project.id}/work-updates",
        json={"content": "Started on the spec"},
        headers=headers_for(team.alice),
    )

    dash = client.get(f"{API}/me/dashboard", headers=headers_for(team.alice)).json()
    assert dash["open_task_counts"] == {"TODO": 2, "IN_PROGRESS": 0, "BLOCKED": 0}
    assert [t["id"] for t in dash["overdue_tasks"]] == [late.id]
    assert [p["id"] for p in dash["projects"]] == [team.project.id]
    assert [u["content"] for u in dash["recent_work_updates"]] == ["Started on the spec"]
