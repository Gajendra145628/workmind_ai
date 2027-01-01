from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.project import Project
from app.models.user import Role, User
from tests.conftest import Team

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]


# --- create / read ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "expected"), [(Role.EMPLOYEE, 403), (Role.PROJECT_MANAGER, 201), (Role.ADMIN, 201)]
)
def test_only_managers_and_admins_create_projects(
    client: TestClient,
    make_user: Callable[..., User],
    headers_for: Headers,
    role: Role,
    expected: int,
) -> None:
    resp = client.post(
        f"{API}/projects", json={"name": "Apollo"}, headers=headers_for(make_user(role))
    )
    assert resp.status_code == expected


def test_creator_becomes_project_manager_member(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    pm = make_user(Role.PROJECT_MANAGER)
    project_id = client.post(
        f"{API}/projects", json={"name": "Apollo"}, headers=headers_for(pm)
    ).json()["id"]
    members = client.get(f"{API}/projects/{project_id}/members", headers=headers_for(pm)).json()
    assert [(m["user_id"], m["project_role"]) for m in members] == [(pm.id, "MANAGER")]


def test_create_rejects_target_before_start(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    body = {"name": "X", "start_date": "2030-02-01", "target_date": "2030-01-01"}
    resp = client.post(f"{API}/projects", json=body, headers=headers_for(make_user(Role.ADMIN)))
    assert resp.status_code == 422


def test_project_visibility(client: TestClient, team: Team, headers_for: Headers) -> None:
    url = f"{API}/projects/{team.project.id}"
    assert client.get(url, headers=headers_for(team.alice)).status_code == 200
    assert client.get(url, headers=headers_for(team.admin)).status_code == 200
    # Non-members get 404, not 403, so project existence isn't revealed.
    assert client.get(url, headers=headers_for(team.outsider)).status_code == 404

    def listed(user: User) -> list[int]:
        return [p["id"] for p in client.get(f"{API}/projects", headers=headers_for(user)).json()]

    assert listed(team.alice) == [team.project.id]
    assert listed(team.outsider) == []
    assert team.project.id in listed(team.admin)


# --- update / archive ---------------------------------------------------------------------------


def test_only_project_managers_update(
    client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}"
    assert (
        client.patch(url, json={"name": "New"}, headers=headers_for(team.alice)).status_code == 403
    )
    assert (
        client.patch(url, json={"name": "New"}, headers=headers_for(team.outsider)).status_code
        == 404
    )

    resp = client.patch(url, json={"name": "Apollo 2"}, headers=headers_for(team.manager))
    assert resp.status_code == 200 and resp.json()["name"] == "Apollo 2"
    audit = db.scalar(select(AuditLog).where(AuditLog.action == "project.updated"))
    assert audit is not None and audit.details == {"name": {"from": "Apollo", "to": "Apollo 2"}}


def test_update_checks_dates_against_stored_values(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}"
    headers = headers_for(team.manager)
    assert client.patch(url, json={"start_date": "2030-03-01"}, headers=headers).status_code == 200
    resp = client.patch(url, json={"target_date": "2030-01-01"}, headers=headers)
    assert resp.status_code == 422
    assert resp.json()["code"] == "business_rule_violation"


def test_archived_project_is_read_only_and_hidden_by_default(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    headers = headers_for(team.manager)
    base = f"{API}/projects/{team.project.id}"
    assert client.post(f"{base}/archive", headers=headers).status_code == 200
    assert client.post(f"{base}/archive", headers=headers).status_code == 409

    assert client.patch(base, json={"name": "X"}, headers=headers).status_code == 422
    assert client.post(f"{base}/tasks", json={"title": "T"}, headers=headers).status_code == 422
    assert client.get(f"{API}/projects", headers=headers).json() == []
    archived = client.get(f"{API}/projects?include_archived=true", headers=headers).json()
    assert [p["id"] for p in archived] == [team.project.id]


def test_a_restored_project_is_listed_and_editable_again(
    client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    headers = headers_for(team.manager)
    base = f"{API}/projects/{team.project.id}"
    assert client.post(f"{base}/restore", headers=headers).status_code == 409  # not archived
    client.post(f"{base}/archive", headers=headers)

    resp = client.post(f"{base}/restore", headers=headers)

    assert resp.status_code == 200 and resp.json()["archived_at"] is None
    assert [p["id"] for p in client.get(f"{API}/projects", headers=headers).json()] == [
        team.project.id
    ]
    assert client.patch(base, json={"name": "Apollo 2"}, headers=headers).status_code == 200
    audit = db.scalar(select(AuditLog).where(AuditLog.action == "project.restored"))
    assert audit is not None and audit.actor_id == team.manager.id


def test_only_project_managers_and_admins_restore(
    client: TestClient, team: Team, headers_for: Headers
) -> None:
    base = f"{API}/projects/{team.project.id}"
    client.post(f"{base}/archive", headers=headers_for(team.manager))

    def restore_as(user: User) -> int:
        return client.post(f"{base}/restore", headers=headers_for(user)).status_code

    assert restore_as(team.alice) == 403
    assert restore_as(team.outsider) == 404
    assert restore_as(team.admin) == 200


# --- members ------------------------------------------------------------------------------------


def test_add_member_rules(
    client: TestClient, team: Team, make_user: Callable[..., User], headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}/members"
    headers = headers_for(team.manager)
    newbie = make_user(Role.EMPLOYEE)
    inactive = make_user(Role.EMPLOYEE, is_active=False)

    assert client.post(url, json={"user_id": newbie.id}, headers=headers).status_code == 201
    assert client.post(url, json={"user_id": newbie.id}, headers=headers).status_code == 409
    assert client.post(url, json={"user_id": inactive.id}, headers=headers).status_code == 404
    assert client.post(url, json={"user_id": 999_999}, headers=headers).status_code == 404
    as_manager = {"user_id": team.outsider.id, "project_role": "MANAGER"}
    assert client.post(url, json=as_manager, headers=headers).status_code == 422
    assert (
        client.post(
            url, json={"user_id": team.outsider.id}, headers=headers_for(team.alice)
        ).status_code
        == 403
    )


def test_cannot_remove_last_manager(client: TestClient, team: Team, headers_for: Headers) -> None:
    url = f"{API}/projects/{team.project.id}/members/{team.manager.id}"
    resp = client.delete(url, headers=headers_for(team.manager))
    assert resp.status_code == 422
    assert "last manager" in resp.json()["detail"]


def test_cannot_remove_member_with_open_tasks(
    client: TestClient, team: Team, make_task: Callable[..., object], headers_for: Headers
) -> None:
    make_task(team.project, team.manager, assignee_id=team.alice.id)
    url = f"{API}/projects/{team.project.id}/members/{team.alice.id}"
    resp = client.delete(url, headers=headers_for(team.manager))
    assert resp.status_code == 422
    assert "1 open task" in resp.json()["detail"]


def test_removed_member_loses_access(
    client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    url = f"{API}/projects/{team.project.id}/members/{team.bob.id}"
    assert client.delete(url, headers=headers_for(team.manager)).status_code == 204
    resp = client.get(f"{API}/projects/{team.project.id}", headers=headers_for(team.bob))
    assert resp.status_code == 404
    assert db.scalar(select(AuditLog).where(AuditLog.action == "project.member_removed"))


def test_members_list_shows_names(client: TestClient, team: Team, headers_for: Headers) -> None:
    resp = client.get(f"{API}/projects/{team.project.id}/members", headers=headers_for(team.bob))
    names = {m["full_name"]: m["project_role"] for m in resp.json()}
    assert names == {"Pat Manager": "MANAGER", "Alice": "MEMBER", "Bob": "MEMBER"}


def test_deleting_project_cascades_memberships(db: Session, team: Team) -> None:
    """Guards the ON DELETE CASCADE in the migration."""
    db.delete(db.get(Project, team.project.id))
    db.commit()
    assert db.get(Project, team.project.id) is None
