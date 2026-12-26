from datetime import date, datetime
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.meeting import ActionItemStatus
from app.schemas.common import PatchModel, RequestModel
from app.schemas.task import TITLE_MAX_LENGTH

MEETING_TITLE_MAX_LENGTH = 200
MEETING_NOTES_MAX_LENGTH = 50_000
OWNER_TEXT_MAX_LENGTH = 200
EVIDENCE_MAX_LENGTH = 1_000
MAX_SELECTED_ITEMS = 100


class MeetingCreate(RequestModel):
    title: str = Field(min_length=1, max_length=MEETING_TITLE_MAX_LENGTH)
    notes: str = Field(min_length=1, max_length=MEETING_NOTES_MAX_LENGTH)


# --- what the model must return (validated before anything is stored) ---------------------------


class ExtractedActionItem(BaseModel):
    title: str = Field(min_length=1)
    owner: str | None = None
    due_date: date | None = None
    evidence: str = ""

    @field_validator("title", mode="before")
    @classmethod
    def _clip_title(cls, value: Any) -> Any:
        return value.strip()[:TITLE_MAX_LENGTH] if isinstance(value, str) else value

    @field_validator("owner", mode="before")
    @classmethod
    def _clip_owner(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()[:OWNER_TEXT_MAX_LENGTH] or None
        return value

    @field_validator("due_date", mode="before")
    @classmethod
    def _only_exact_dates(cls, value: Any) -> date | None:
        """Keep a due date only if the model gave a real ISO date; drop guesses like 'soon'."""
        if not isinstance(value, str):
            return value if isinstance(value, date) else None
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None

    @field_validator("evidence", mode="before")
    @classmethod
    def _clip_evidence(cls, value: Any) -> Any:
        return (value or "")[:EVIDENCE_MAX_LENGTH] if isinstance(value, str | None) else value


class MeetingAnalysis(BaseModel):
    summary: str = Field(min_length=1)
    decisions: list[str] = Field(default_factory=list)
    action_items: list[ExtractedActionItem] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)

    @field_validator("decisions", "risks", "open_questions", "action_items", mode="before")
    @classmethod
    def _null_is_empty(cls, value: Any) -> Any:
        return [] if value is None else value


# --- API ----------------------------------------------------------------------------------------


class ActionItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    title: str
    owner_text: str | None = Field(description="The owner as written in the notes")
    owner_id: int | None = Field(description="The project member it was matched to, if any")
    due_date: date | None
    evidence: str
    status: ActionItemStatus
    task_id: int | None = Field(description="The task created when the item was confirmed")


class MeetingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    title: str
    notes: str
    summary: str
    decisions: list[str]
    risks: list[str]
    open_questions: list[str]
    created_by: int | None
    created_at: datetime
    action_items: list[ActionItemRead]


class ActionItemUpdate(PatchModel):
    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset({"owner_id", "due_date"})

    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX_LENGTH)
    owner_id: int | None = None
    due_date: date | None = None


class ActionItemSelection(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=MAX_SELECTED_ITEMS)
