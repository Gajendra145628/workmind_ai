from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import RequestModel
from app.schemas.metrics import ProjectMetrics
from app.schemas.task import TaskSummary, WorkUpdateRead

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


class StandupFacts(BaseModel):
    """What the draft is based on: the user's own activity, read from the database."""

    since: datetime
    completed: list[TaskSummary]
    work_updates: list[WorkUpdateRead]
    in_progress: list[TaskSummary]
    blocked: list[TaskSummary]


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
