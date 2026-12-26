from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.core.security import BCRYPT_MAX_BYTES
from app.models.user import Role
from app.schemas.common import RequestModel


class UserCreate(RequestModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    # Kept exactly as typed: sign-in compares the untrimmed password.
    password: Annotated[str, StringConstraints(strip_whitespace=False, min_length=8)]

    @field_validator("password")
    @classmethod
    def _password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > BCRYPT_MAX_BYTES:
            raise ValueError(f"password must be at most {BCRYPT_MAX_BYTES} bytes")
        return value


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime


class UserSummary(BaseModel):
    """Directory entry: enough to pick someone and know which project roles they can have."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: Role


class UserAdminUpdate(BaseModel):
    """Admin-only changes. Omitted fields are left unchanged."""

    role: Role | None = None
    is_active: bool | None = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_in: int
    user: UserRead
