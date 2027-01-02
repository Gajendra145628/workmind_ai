from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import RequestModel
from app.schemas.metrics import ProjectMetrics
from app.schemas.task import TaskSummary

STANDUP_MAX_LENGTH = 5_000


class ProjectReport(BaseModel):
    metrics: ProjectMetrics = Field(description="The numbers, straight from the database")
    narrative: str | None = Field(
        description="An AI-written summary of the metrics; null if the AI service is unavailable"
    )
    narrative_error: str | None = Field(
        default=None, description="Why there is no narrative, when it is null"
    )
    generated_at: datetime


class StandupTask(TaskSummary):
    project: str
    status_note: str | None = Field(
        default=None, description="Note of the last status change, such as why it is blocked"
    )


class StandupNote(BaseModel):
    content: str
    project: str
    task_title: str | None


class StandupFacts(BaseModel):
    """What the draft is based on: the user's own activity, read from the database."""

    since: datetime = Field(description="Start of the last working day")
    today: date
    completed: list[StandupTask]
    work_updates: list[StandupNote]
    in_progress: list[StandupTask]
    blocked: list[StandupTask]
    up_next: list[StandupTask] = Field(description="The next few tasks that are not started")


class StandupDraft(BaseModel):
    standup_date: date
    draft: str
    ai_generated: bool = Field(
        description="False when the AI was unavailable and a plain template was used"
    )
    facts: StandupFacts


class StandupCreate(RequestModel):
    content: str = Field(min_length=1, max_length=STANDUP_MAX_LENGTH)


class StandupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    standup_date: date
    content: str
    created_at: datetime
    updated_at: datetime
