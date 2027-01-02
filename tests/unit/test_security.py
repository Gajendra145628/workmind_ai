from datetime import UTC, datetime, timedelta

import jwt
import pytest
from freezegun import freeze_time

from app.core.config import get_settings
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_hash_and_verify_round_trip() -> None:
    hashed = hash_password("s3cret-password")
    assert hashed != "s3cret-password"
    assert verify_password("s3cret-password", hashed)


def test_verify_rejects_wrong_password() -> None:
    assert not verify_password("wrong", hash_password("right-password"))


def test_hashes_are_salted() -> None:
    assert hash_password("same-password") != hash_password("same-password")


def test_verify_returns_false_for_malformed_hash() -> None:
    assert verify_password("anything", "not-a-bcrypt-hash") is False


def test_token_round_trip_carries_subject_and_claims() -> None:
    token = create_access_token(42, {"role": "ADMIN"})
    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "ADMIN"


def test_expired_token_is_rejected() -> None:
    with freeze_time("2026-01-01 00:00:00"):
        token = create_access_token(1)
    minutes = get_settings().access_token_expire_minutes
    with (
        freeze_time(datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=minutes, seconds=1)),
        pytest.raises(InvalidTokenError),
    ):
        decode_access_token(token)


def test_token_signed_with_other_secret_is_rejected() -> None:
    forged = jwt.encode(
        {"sub": "1", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "some-other-secret-that-is-long-enough-123456",
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_unsigned_token_is_rejected() -> None:
    unsigned = jwt.encode(
        {"sub": "1", "exp": datetime.now(UTC) + timedelta(minutes=5)}, key=None, algorithm="none"
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned)


def test_token_without_subject_is_rejected() -> None:
    settings = get_settings()
    token = jwt.encode(
        {"exp": datetime.now(UTC) + timedelta(minutes=5)},
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


@pytest.mark.parametrize("garbage", ["", "abc", "a.b.c"])
def test_garbage_token_is_rejected(garbage: str) -> None:
    with pytest.raises(InvalidTokenError):
        decode_access_token(garbage)
