from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession, LLMDep
from app.models.standup import Standup
from app.schemas.metrics import Dashboard
from app.schemas.report import StandupCreate, StandupDraft, StandupRead
from app.schemas.task import TaskListParams, TaskRead
from app.services.metrics_service import MetricsService
from app.services.standup_service import StandupService
from app.services.task_service import TaskService

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/tasks", response_model=list[TaskRead])
def my_tasks(
    params: Annotated[TaskListParams, Query()], user: CurrentUser, db: DbSession
) -> list[TaskRead]:
    """Tasks assigned to the current user. `assignee_id` in the query is ignored."""
    return [TaskRead.model_validate(t) for t in TaskService(db, user).list_mine(params)]


@router.get("/dashboard", response_model=Dashboard)
def my_dashboard(user: CurrentUser, db: DbSession) -> Dashboard:
    return MetricsService(db, user).dashboard()


@router.post("/standup/draft", response_model=StandupDraft)
def draft_standup(user: CurrentUser, db: DbSession, llm: LLMDep) -> StandupDraft:
    """A short text to read aloud, drafted from your activity since the last working day.
    Nothing is saved: edit it, then
    `POST /me/standup`. Without the AI service you get a plain draft (`ai_generated: false`)."""
    return StandupService(db, user, llm).draft()


@router.post("/standup", response_model=StandupRead)
def save_standup(data: StandupCreate, user: CurrentUser, db: DbSession, llm: LLMDep) -> Standup:
    """Save today's stand-up. Saving again on the same day replaces it."""
    return StandupService(db, user, llm).save(data)


@router.get("/standups", response_model=list[StandupRead])
def my_standups(user: CurrentUser, db: DbSession, llm: LLMDep) -> list[Standup]:
    """Your recent stand-ups, newest first."""
    return StandupService(db, user, llm).recent()
