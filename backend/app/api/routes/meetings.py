from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession, LLMDep
from app.models.meeting import Meeting
from app.schemas.meeting import (
    ActionItemSelection,
    ActionItemUpdate,
    MeetingCreate,
    MeetingRead,
)
from app.services.meeting_service import MeetingService

router = APIRouter(tags=["meetings"])


@router.post(
    "/projects/{project_id}/meetings",
    response_model=MeetingRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_meeting(
    project_id: int, data: MeetingCreate, user: CurrentUser, db: DbSession, llm: LLMDep
) -> Meeting:
    """Store meeting notes with an AI summary and *proposed* action items.

    No task is created yet: review the proposals, then confirm the ones you want. Returns 503
    (`llm_unavailable`) or 502 (`llm_bad_output`) if the AI can't analyze the notes; nothing
    is stored then.
    """
    return MeetingService(db, user, llm).submit(project_id, data)


@router.get("/projects/{project_id}/meetings", response_model=list[MeetingRead])
def list_meetings(project_id: int, user: CurrentUser, db: DbSession, llm: LLMDep) -> list[Meeting]:
    """The project's meetings, newest first."""
    return MeetingService(db, user, llm).list_for_project(project_id)


@router.get("/meetings/{meeting_id}", response_model=MeetingRead)
def get_meeting(meeting_id: int, user: CurrentUser, db: DbSession, llm: LLMDep) -> Meeting:
    return MeetingService(db, user, llm).get(meeting_id)


@router.patch("/meetings/{meeting_id}/action-items/{item_id}", response_model=MeetingRead)
def update_action_item(
    meeting_id: int,
    item_id: int,
    changes: ActionItemUpdate,
    user: CurrentUser,
    db: DbSession,
    llm: LLMDep,
) -> Meeting:
    """Edit a proposed item's title, owner or due date before confirming it."""
    return MeetingService(db, user, llm).update_item(meeting_id, item_id, changes)


@router.post("/meetings/{meeting_id}/confirm", response_model=MeetingRead)
def confirm_action_items(
    meeting_id: int, selection: ActionItemSelection, user: CurrentUser, db: DbSession, llm: LLMDep
) -> Meeting:
    """Create a task for each selected proposal. All or nothing: one invalid item stops all."""
    return MeetingService(db, user, llm).confirm(meeting_id, selection.item_ids)


@router.post("/meetings/{meeting_id}/reject", response_model=MeetingRead)
def reject_action_items(
    meeting_id: int, selection: ActionItemSelection, user: CurrentUser, db: DbSession, llm: LLMDep
) -> Meeting:
    return MeetingService(db, user, llm).reject(meeting_id, selection.item_ids)
