import json
import logging

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.schemas.user import UserCreate


def test_user_create_accepts_valid_input() -> None:
    user = UserCreate(email="a@example.com", full_name="  Ada Lovelace  ", password="longenough")
    assert user.full_name == "Ada Lovelace"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "not-an-email"),
        ("full_name", "   "),
        ("password", "short"),
        # 25 x 3-byte characters = 75 bytes > bcrypt's 72-byte limit, despite only 25 chars.
        ("password", "€" * 25),
    ],
)
def test_user_create_rejects_invalid_input(field: str, value: str) -> None:
    data = {"email": "a@example.com", "full_name": "Ada", "password": "longenough"}
    data[field] = value
    with pytest.raises(ValidationError):
        UserCreate(**data)


def test_settings_reject_short_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(jwt_secret="too-short", _env_file=None)  # type: ignore[call-arg]


def test_settings_validate_timezone() -> None:
    secret = "s" * 40
    assert Settings(jwt_secret=secret, timezone="Asia/Kolkata", _env_file=None).timezone  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(jwt_secret=secret, timezone="Mars/Olympus", _env_file=None)  # type: ignore[call-arg]


def test_json_formatter_includes_extra_fields() -> None:
    record = logging.makeLogRecord(
        {"name": "t", "levelname": "INFO", "msg": "hello %s", "args": ("world",), "path": "/x"}
    )
    line = json.loads(JsonFormatter().format(record))
    assert line["msg"] == "hello world"
    assert line["path"] == "/x"
    assert line["level"] == "INFO"
