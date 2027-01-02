from datetime import date, datetime
from typing import ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.project import ProjectRole, ProjectStatus
from app.models.user import Role
from app.schemas.common import PatchModel, RequestModel

NAME_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 10_000


def ensure_dates_ordered(start: date | None, target: date | None) -> None:
    if start is not None and target is not None and target < start:
        raise ValueError("target_date must be on or after start_date")


class ProjectCreate(RequestModel):
    name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    description: str = Field(default="", max_length=DESCRIPTION_MAX_LENGTH)
    start_date: date | None = None
    target_date: date | None = None
    status: ProjectStatus = ProjectStatus.ACTIVE

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        ensure_dates_ordered(self.start_date, self.target_date)
        return self


class ProjectUpdate(PatchModel):
    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset({"start_date", "target_date"})

    name: str | None = Field(default=None, min_length=1, max_length=NAME_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)
    start_date: date | None = None
    target_date: date | None = None
    status: ProjectStatus | None = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    start_date: date | None
    target_date: date | None
    status: ProjectStatus
    created_by: int | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MemberAdd(BaseModel):
    user_id: int
    project_role: ProjectRole = ProjectRole.MEMBER


class MemberRoleUpdate(BaseModel):
    project_role: ProjectRole


class MemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str
    email: str
    account_role: Role
    project_role: ProjectRole
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def _flatten_user(cls, member: object) -> object:
        user = getattr(member, "user", None)
        if user is None:
            return member
        return {
            "user_id": member.user_id,  # type: ignore[attr-defined]
            "full_name": user.full_name,
            "email": user.email,
            "account_role": user.role,
            "project_role": member.project_role,  # type: ignore[attr-defined]
            "created_at": member.created_at,  # type: ignore[attr-defined]
        }
