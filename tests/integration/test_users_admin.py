from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.project import Project
from app.models.task import Task, TaskStatus
from app.models.user import Role, User
from app.services.project_service import ProjectService
from tests.conftest import DEFAULT_PASSWORD, Team

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]


@pytest.mark.parametrize(
    ("role", "expected"),
    [(Role.ADMIN, 200), (Role.PROJECT_MANAGER, 403), (Role.EMPLOYEE, 403)],
)
def test_only_admin_can_list_users(
    client: TestClient,
    make_user: Callable[..., User],
    headers_for: Headers,
    role: Role,
    expected: int,
) -> None:
    caller = make_user(role)
    resp = client.get(f"{API}/users", headers=headers_for(caller))
    assert resp.status_code == expected
    if expected == 403:
        assert resp.json()["code"] == "forbidden"


@pytest.mark.parametrize("role", [Role.PROJECT_MANAGER, Role.EMPLOYEE])
def test_non_admin_cannot_change_roles(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers, role: Role
) -> None:
    caller = make_user(role)
    resp = client.patch(
        f"{API}/users/{caller.id}", json={"role": "ADMIN"}, headers=headers_for(caller)
    )
    assert resp.status_code == 403


def test_admin_promotes_user_and_change_is_audited(
    client: TestClient, db: Session, make_user: Callable[..., User], headers_for: Headers
) -> None:
    admin = make_user(Role.ADMIN)
    target = make_user(Role.EMPLOYEE)

    resp = client.patch(
        f"{API}/users/{target.id}", json={"role": "PROJECT_MANAGER"}, headers=headers_for(admin)
    )
    assert resp.status_code == 200
    assert resp.json()["role"] == "PROJECT_MANAGER"

    audit = db.scalar(select(AuditLog).where(AuditLog.action == "user.updated"))
    assert audit is not None
    assert audit.actor_id == admin.id
    assert audit.details == {"role": {"from": "EMPLOYEE", "to": "PROJECT_MANAGER"}}


def test_noop_update_writes_no_audit_entry(
    client: TestClient, db: Session, make_user: Callable[..., User], headers_for: Headers
) -> None:
    admin = make_user(Role.ADMIN)
    target = make_user(Role.EMPLOYEE)
    resp = client.patch(
        f"{API}/users/{target.id}", json={"role": "EMPLOYEE"}, headers=headers_for(admin)
    )
    assert resp.status_code == 200
    assert db.scalar(select(AuditLog).where(AuditLog.action == "user.updated")) is None


def test_demotion_takes_effect_immediately_despite_role_claim_in_token(
    client: TestClient, db: Session, make_user: Callable[..., User], headers_for: Headers
) -> None:
    admin = make_user(Role.ADMIN)
    other_admin = make_user(Role.ADMIN)
    headers = headers_for(other_admin)  # token carries role=ADMIN
    assert client.get(f"{API}/users", headers=headers).status_code == 200

    client.patch(
        f"{API}/users/{other_admin.id}", json={"role": "EMPLOYEE"}, headers=headers_for(admin)
    )
    assert client.get(f"{API}/users", headers=headers).status_code == 403


@pytest.mark.parametrize("changes", [{"role": "EMPLOYEE"}, {"is_active": False}])
def test_admin_cannot_lock_themselves_out(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers, changes: dict
) -> None:
    admin = make_user(Role.ADMIN)
    resp = client.patch(f"{API}/users/{admin.id}", json=changes, headers=headers_for(admin))
    assert resp.status_code == 422
    assert resp.json()["code"] == "business_rule_violation"


def test_admin_deactivates_user_who_then_cannot_log_in(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    admin = make_user(Role.ADMIN)
    target = make_user(email="leaver@example.com")
    resp = client.patch(
        f"{API}/users/{target.id}", json={"is_active": False}, headers=headers_for(admin)
    )
    assert resp.status_code == 200 and resp.json()["is_active"] is False
    login = client.post(
        f"{API}/auth/login", data={"username": "leaver@example.com", "password": DEFAULT_PASSWORD}
    )
    assert login.status_code == 401


def test_update_unknown_user_is_404(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    admin = make_user(Role.ADMIN)
    resp = client.patch(f"{API}/users/999999", json={"role": "ADMIN"}, headers=headers_for(admin))
    assert resp.status_code == 404


def test_invalid_role_value_is_422(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    admin = make_user(Role.ADMIN)
    target = make_user()
    resp = client.patch(
        f"{API}/users/{target.id}", json={"role": "SUPERUSER"}, headers=headers_for(admin)
    )
    assert resp.status_code == 422


@pytest.mark.parametrize(
    ("role", "expected"),
    [(Role.ADMIN, 200), (Role.PROJECT_MANAGER, 200), (Role.EMPLOYEE, 403)],
)
def test_directory_is_for_managers_and_admins(
    client: TestClient,
    make_user: Callable[..., User],
    headers_for: Headers,
    role: Role,
    expected: int,
) -> None:
    resp = client.get(f"{API}/users/directory", headers=headers_for(make_user(role)))
    assert resp.status_code == expected


def test_directory_lists_active_users_without_account_details(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    manager = make_user(Role.PROJECT_MANAGER, full_name="Pat")
    active = make_user(full_name="Active Annie")
    gone = make_user(full_name="Gone Gary", is_active=False)

    entries = client.get(f"{API}/users/directory", headers=headers_for(manager)).json()

    by_id = {entry["id"]: entry for entry in entries}
    assert active.id in by_id
    assert gone.id not in by_id
    assert set(by_id[active.id]) == {"id", "email", "full_name", "role"}


def _open_work(client: TestClient, user: User, headers: dict[str, str]) -> dict:
    resp = client.get(f"{API}/users/{user.id}/open-work", headers=headers)
    assert resp.status_code == 200
    return resp.json()


def test_open_work_counts_only_unfinished_tasks_in_active_projects(
    client: TestClient,
    db: Session,
    team: Team,
    make_user: Callable[..., User],
    headers_for: Headers,
    make_project: Callable[..., Project],
    make_task: Callable[..., Task],
) -> None:
    admin = headers_for(make_user(Role.ADMIN))
    make_task(team.project, team.manager, assignee_id=team.alice.id)
    done = make_task(team.project, team.manager, assignee_id=team.alice.id)
    done.status = TaskStatus.COMPLETED
    old = make_project(team.manager, members=[team.alice], name="Old")
    make_task(old, team.manager, assignee_id=team.alice.id)
    ProjectService(db, team.manager).archive(old.id)

    assert _open_work(client, team.alice, admin) == {"open_tasks": 1, "only_manager_of": []}
    assert _open_work(client, team.manager, admin) == {
        "open_tasks": 0,
        "only_manager_of": [team.project.name],
    }


def test_only_another_active_manager_can_take_over(
    client: TestClient,
    db: Session,
    make_user: Callable[..., User],
    headers_for: Headers,
    make_project: Callable[..., Project],
) -> None:
    admin = headers_for(make_user(Role.ADMIN))
    first, second = make_user(Role.PROJECT_MANAGER), make_user(Role.PROJECT_MANAGER)
    make_project(first, managers=[second], name="Shared")
    assert _open_work(client, first, admin)["only_manager_of"] == []

    second.is_active = False
    db.commit()
    assert _open_work(client, first, admin)["only_manager_of"] == ["Shared"]


def test_open_work_is_for_admins_and_known_users(
    client: TestClient, make_user: Callable[..., User], headers_for: Headers
) -> None:
    manager = make_user(Role.PROJECT_MANAGER)
    path = f"{API}/users/{manager.id}/open-work"
    assert client.get(path, headers=headers_for(manager)).status_code == 403
    admin = headers_for(make_user(Role.ADMIN))
    assert client.get(f"{API}/users/999999/open-work", headers=admin).status_code == 404
