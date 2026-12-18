from datetime import date, datetime
from typing import ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.task import TaskPriority, TaskStatus
from app.repositories.task_repository import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.schemas.common import PatchModel

TITLE_MAX_LENGTH = 300
DESCRIPTION_MAX_LENGTH = 10_000
NOTE_MAX_LENGTH = 5_000


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)
    description: str = Field(default="", max_length=DESCRIPTION_MAX_LENGTH)
    assignee_id: int | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    due_date: date | None = None


class TaskUpdate(PatchModel):
    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset({"assignee_id", "due_date"})

    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)
    assignee_id: int | None = None
    priority: TaskPriority | None = None
    due_date: date | None = None


class StatusChange(BaseModel):
    status: TaskStatus
    note: str | None = Field(default=None, max_length=NOTE_MAX_LENGTH)

    @model_validator(mode="after")
    def _blocked_needs_reason(self) -> Self:
        if self.status == TaskStatus.BLOCKED and not (self.note and self.note.strip()):
            raise ValueError("a note explaining the blocker is required when status is BLOCKED")
        return self


class TaskListParams(BaseModel):
    """Query-string filters for task lists."""

    status: list[TaskStatus] | None = None
    priority: TaskPriority | None = None
    assignee_id: int | None = None
    due_before: date | None = None
    due_after: date | None = None
    overdue: bool = False
    include_archived: bool = False
    limit: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)
    offset: int = Field(default=0, ge=0)


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    title: str
    description: str
    assignee_id: int | None
    created_by: int | None
    priority: TaskPriority
    status: TaskStatus
    due_date: date | None
    is_overdue: bool
    completed_at: datetime | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TaskSummary(BaseModel):
    """Compact task view for dashboards and reports."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    title: str
    assignee_id: int | None
    priority: TaskPriority
    status: TaskStatus
    due_date: date | None


class StatusHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: TaskStatus | None
    to_status: TaskStatus
    changed_by: int | None
    note: str | None
    changed_at: datetime


class WorkUpdateCreate(BaseModel):
    content: str = Field(min_length=1, max_length=NOTE_MAX_LENGTH)
    task_id: int | None = None


class WorkUpdateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    task_id: int | None
    user_id: int | None
    content: str
    created_at: datetime
