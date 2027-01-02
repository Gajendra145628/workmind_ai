"""Meeting notes → reviewed action items → tasks.

1. `analyze` asks the model for a summary, decisions, action items, risks and open questions.
   Nothing is stored (the assistant's `summarize_meeting` tool uses this).
2. `submit` analyzes and stores the meeting. Its action items start as PROPOSED, with owners
   matched to active project members by full name, email, or an unambiguous first name.
3. The meeting's author or a project manager edits, rejects or confirms the proposals.
   Confirming creates the tasks through `TaskService` (so every task rule applies), all in one
   transaction: if any item can't become a task, none do.
"""

from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMRequest
from app.ai.structured import generate_structured
from app.ai.work_prompts import MEETING_SYSTEM_PROMPT, MeetingContext, build_meeting_prompt
from app.core import clock
from app.core.errors import (
    AppError,
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.meeting import ActionItemStatus, Meeting, MeetingActionItem
from app.models.project import ProjectMember
from app.models.user import User
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.meeting import (
    ActionItemUpdate,
    ExtractedActionItem,
    MeetingAnalysis,
    MeetingCreate,
)
from app.schemas.task import TaskCreate
from app.services import audit_service
from app.services.changes import apply_changes
from app.services.project_access import ProjectAccess, ensure_not_archived
from app.services.task_service import TaskService


class MeetingService:
    def __init__(self, db: Session, actor: User, llm: LLMClient) -> None:
        self._db = db
        self._actor = actor
        self._llm = llm
        self._access = ProjectAccess(db, actor)
        self._meetings = MeetingRepository(db)
        self._projects = ProjectRepository(db)

    # --- analysis -------------------------------------------------------------------------------

    def analyze(self, project_id: int, data: MeetingCreate) -> MeetingAnalysis:
        self._access.viewable_project(project_id)
        return self._analyze(data, self._active_members(project_id))

    def submit(self, project_id: int, data: MeetingCreate) -> Meeting:
        ensure_not_archived(self._access.viewable_project(project_id))
        members = self._active_members(project_id)
        analysis = self._analyze(data, members)
        meeting = Meeting(
            project_id=project_id,
            title=data.title,
            notes=data.notes,
            summary=analysis.summary,
            decisions=analysis.decisions,
            risks=analysis.risks,
            open_questions=analysis.open_questions,
            created_by=self._actor.id,
            action_items=[_proposal(item, members) for item in analysis.action_items],
        )
        self._db.add(meeting)
        self._db.flush()
        self._audit("meeting.created", meeting, {"action_items": len(meeting.action_items)})
        self._db.commit()
        return meeting

    # --- review ---------------------------------------------------------------------------------

    def update_item(self, meeting_id: int, item_id: int, changes: ActionItemUpdate) -> Meeting:
        meeting = self._reviewable(meeting_id)
        (item,) = self._proposed_items(meeting, [item_id])
        values = changes.changes()
        if values.get("owner_id") is not None:
            self._ensure_active_member(meeting.project_id, values["owner_id"])
        if apply_changes(item, values):
            self._db.commit()
        return meeting

    def confirm(self, meeting_id: int, item_ids: Sequence[int]) -> Meeting:
        """Turn the selected proposals into tasks, all or nothing."""
        meeting = self._reviewable(meeting_id)
        try:
            for item in self._proposed_items(meeting, item_ids):
                self._create_task(meeting, item)
            self._audit("meeting.items_confirmed", meeting, {"item_ids": sorted(item_ids)})
            self._db.commit()
        except AppError:
            self._db.rollback()
            raise
        return meeting

    def reject(self, meeting_id: int, item_ids: Sequence[int]) -> Meeting:
        meeting = self._reviewable(meeting_id)
        for item in self._proposed_items(meeting, item_ids):
            item.status = ActionItemStatus.REJECTED
        self._audit("meeting.items_rejected", meeting, {"item_ids": sorted(item_ids)})
        self._db.commit()
        return meeting

    # --- queries --------------------------------------------------------------------------------

    def get(self, meeting_id: int) -> Meeting:
        meeting = self._meetings.find(meeting_id)
        if meeting is None or not self._can_view(meeting.project_id):
            raise NotFoundError(f"Meeting {meeting_id} not found")
        return meeting

    def list_for_project(self, project_id: int) -> list[Meeting]:
        self._access.viewable_project(project_id)
        return self._meetings.list_for_project(project_id)

    # --- helpers --------------------------------------------------------------------------------

    def _analyze(self, data: MeetingCreate, members: Sequence[ProjectMember]) -> MeetingAnalysis:
        context = MeetingContext(
            title=data.title,
            notes=data.notes,
            meeting_date=clock.today().isoformat(),
            member_names=[member.user.full_name for member in members],
        )
        request = LLMRequest(system=MEETING_SYSTEM_PROMPT, prompt=build_meeting_prompt(context))
        return generate_structured(self._llm, request, MeetingAnalysis)

    def _create_task(self, meeting: Meeting, item: MeetingActionItem) -> None:
        try:
            task = TaskService(self._db, self._actor).stage(
                meeting.project_id, _task_for(meeting, item)
            )
        except AppError as exc:
            raise type(exc)(f"'{item.title}': {exc.message}") from exc
        item.task_id = task.id
        item.status = ActionItemStatus.CONFIRMED

    def _reviewable(self, meeting_id: int) -> Meeting:
        meeting = self.get(meeting_id)
        ensure_not_archived(self._access.viewable_project(meeting.project_id))
        is_author = meeting.created_by == self._actor.id
        if not is_author and not self._access.is_manager(meeting.project_id):
            raise PermissionDeniedError(
                "Only the meeting's author or a project manager can review its action items"
            )
        return meeting

    def _proposed_items(self, meeting: Meeting, item_ids: Sequence[int]) -> list[MeetingActionItem]:
        items = self._meetings.items_for_update(meeting.id, item_ids)
        missing = sorted(set(item_ids) - {item.id for item in items})
        if missing:
            raise NotFoundError(f"Action items {missing} are not in meeting {meeting.id}")
        for item in items:
            if not item.is_proposed:
                raise ConflictError(f"Action item {item.id} was already {item.status.lower()}")
        return items

    def _active_members(self, project_id: int) -> list[ProjectMember]:
        members = self._projects.list_members(project_id)
        return [member for member in members if member.user.is_active]

    def _ensure_active_member(self, project_id: int, user_id: int) -> None:
        if user_id not in {member.user_id for member in self._active_members(project_id)}:
            raise BusinessRuleError("The owner must be an active member of the project")

    def _can_view(self, project_id: int) -> bool:
        try:
            self._access.viewable_project(project_id)
        except NotFoundError:
            return False
        return True

    def _audit(self, action: str, meeting: Meeting, details: dict) -> None:
        audit_service.record(
            self._db,
            actor_id=self._actor.id,
            action=action,
            entity_type="meeting",
            entity_id=meeting.id,
            details={"project_id": meeting.project_id, **details},
        )


def match_owner(owner_text: str | None, members: Sequence[ProjectMember]) -> int | None:
    """The member the notes name: full name or email (any case), or a unique first name.

    Returns None when nobody (or more than one person) matches: a person reviews it then.
    """
    if not owner_text:
        return None
    wanted = owner_text.strip().casefold()
    for member in members:
        if wanted in (member.user.full_name.casefold(), member.user.email.casefold()):
            return member.user_id
    by_first_name = [m.user_id for m in members if _first_name(m) == wanted]
    return by_first_name[0] if len(by_first_name) == 1 else None


def _first_name(member: ProjectMember) -> str:
    return member.user.full_name.split(maxsplit=1)[0].casefold()


def _proposal(item: ExtractedActionItem, members: Sequence[ProjectMember]) -> MeetingActionItem:
    return MeetingActionItem(
        title=item.title,
        owner_text=item.owner,
        owner_id=match_owner(item.owner, members),
        due_date=item.due_date,
        evidence=item.evidence,
        status=ActionItemStatus.PROPOSED,
    )


def _task_for(meeting: Meeting, item: MeetingActionItem) -> TaskCreate:
    source = f'From the meeting "{meeting.title}" on {meeting.created_at.date().isoformat()}.'
    description = f"{source}\n\n> {item.evidence}" if item.evidence else source
    return TaskCreate(
        title=item.title,
        description=description,
        assignee_id=item.owner_id,
        due_date=item.due_date,
    )
