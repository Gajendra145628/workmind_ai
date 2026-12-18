from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit import AuditLog
from app.models.user import Role, User
from tests.conftest import DEFAULT_PASSWORD

API = "/api/v1"


def _register(client: TestClient, **overrides: str):
    body = {"email": "new.user@example.com", "full_name": "New User", "password": "a-good-password"}
    body.update(overrides)
    return client.post(f"{API}/auth/register", json=body)


def _login(client: TestClient, email: str, password: str):
    return client.post(f"{API}/auth/login", data={"username": email, "password": password})


# --- registration -------------------------------------------------------------------------------


def test_register_creates_employee_and_hides_password(client: TestClient, db: Session) -> None:
    resp = _register(client)
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "new.user@example.com"
    assert body["role"] == "EMPLOYEE"
    assert "password" not in body and "password_hash" not in body

    audit = db.scalar(select(AuditLog).where(AuditLog.action == "user.registered"))
    assert audit is not None and audit.entity_id == str(body["id"])


def test_register_cannot_self_assign_role(client: TestClient) -> None:
    resp = _register(client, role="ADMIN")
    assert resp.status_code == 201
    assert resp.json()["role"] == "EMPLOYEE"


def test_register_normalizes_email_and_rejects_case_insensitive_duplicate(
    client: TestClient,
) -> None:
    assert _register(client, email="Mixed.Case@Example.com").json()["email"] == (
        "mixed.case@example.com"
    )
    resp = _register(client, email="MIXED.case@example.COM")
    assert resp.status_code == 409
    assert resp.json()["code"] == "conflict"


def test_register_validates_input(client: TestClient) -> None:
    assert _register(client, password="short").status_code == 422
    assert _register(client, email="nope").status_code == 422


# --- login --------------------------------------------------------------------------------------


def test_login_returns_token_usable_on_protected_route(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    user = make_user(Role.PROJECT_MANAGER, email="pm@example.com")
    resp = _login(client, "PM@example.com", DEFAULT_PASSWORD)
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["id"] == user.id
    assert body["expires_in"] == get_settings().access_token_expire_minutes * 60

    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == "PROJECT_MANAGER"


def test_login_wrong_password_and_unknown_email_give_same_401(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user(email="known@example.com")
    wrong = _login(client, "known@example.com", "not-the-password")
    unknown = _login(client, "nobody@example.com", "whatever-password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.headers["WWW-Authenticate"] == "Bearer"


def test_inactive_user_cannot_log_in(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user(email="gone@example.com", is_active=False)
    assert _login(client, "gone@example.com", DEFAULT_PASSWORD).status_code == 401


# --- protected routes ---------------------------------------------------------------------------


def test_protected_route_requires_token(client: TestClient) -> None:
    assert client.get(f"{API}/users/me").status_code == 401


def test_protected_route_rejects_bad_and_expired_tokens(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    user = make_user()
    settings = get_settings()
    expired = jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(UTC) - timedelta(seconds=1)},
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    non_numeric_sub = jwt.encode(
        {"sub": "abc", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    for token in ["garbage", expired, non_numeric_sub]:
        resp = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401, token


def test_token_stops_working_after_deactivation(
    client: TestClient,
    db: Session,
    make_user: Callable[..., User],
    headers_for: Callable[[User], dict[str, str]],
) -> None:
    user = make_user()
    headers = headers_for(user)
    assert client.get(f"{API}/users/me", headers=headers).status_code == 200

    user.is_active = False
    db.commit()
    assert client.get(f"{API}/users/me", headers=headers).status_code == 401


def test_token_for_deleted_user_is_rejected(
    client: TestClient,
    db: Session,
    make_user: Callable[..., User],
    headers_for: Callable[[User], dict[str, str]],
) -> None:
    user = make_user()
    headers = headers_for(user)
    db.delete(user)
    db.commit()
    assert client.get(f"{API}/users/me", headers=headers).status_code == 401
