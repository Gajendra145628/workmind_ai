"""Daily stand-ups: draft from the user's own activity, edit, then save.

The draft is never stored by itself: the user reviews and edits it, then saves it with
`save`, which keeps one stand-up per user per day (saving again replaces that day's text).
If the language model is unavailable, the draft falls back to a plain template built from
the same facts, so the feature keeps working without AI.
"""

from dataclasses import replace
from datetime import timedelta

from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMRequest
from app.ai.work_prompts import STANDUP_SYSTEM_PROMPT, build_standup_prompt, task_line
from app.core import clock
from app.core.errors import LLMUnavailableError
from app.models.standup import Standup
from app.models.task import TaskStatus
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.repositories.standup_repository import StandupRepository
from app.repositories.task_repository import MAX_PAGE_SIZE, TaskFilter, TaskRepository
from app.repositories.work_update_repository import WorkUpdateFilter, WorkUpdateRepository
from app.schemas.report import StandupCreate, StandupDraft, StandupFacts
from app.schemas.task import TaskSummary

STANDUP_LOOKBACK = timedelta(days=1)
RECENT_STANDUPS_LIMIT = 14
NOTHING = "- Nothing"


class StandupService:
    def __init__(self, db: Session, actor: User, llm: LLMClient) -> None:
        self._db = db
        self._actor = actor
        self._llm = llm
        self._tasks = TaskRepository(db)
        self._standups = StandupRepository(db)

    def draft(self) -> StandupDraft:
        facts = self._facts()
        text, ai_generated = self._write_draft(facts)
        return StandupDraft(
            standup_date=clock.today(), draft=text, ai_generated=ai_generated, facts=facts
        )

    def save(self, data: StandupCreate) -> Standup:
        """Save today's stand-up, replacing one already saved today."""
        standup = self._standups.find_for_day(self._actor.id, clock.today())
        if standup is None:
            standup = Standup(user_id=self._actor.id, standup_date=clock.today())
            self._db.add(standup)
        standup.content = data.content
        self._db.commit()
        return standup

    def recent(self) -> list[Standup]:
        return self._standups.recent(self._actor.id, RECENT_STANDUPS_LIMIT)

    def _write_draft(self, facts: StandupFacts) -> tuple[str, bool]:
        """The draft text, and whether the language model wrote it."""
        prompt = build_standup_prompt(self._actor.full_name, facts)
        try:
            return self._llm.generate(LLMRequest(STANDUP_SYSTEM_PROMPT, prompt)), True
        except LLMUnavailableError:
            return plain_standup(facts), False

    def _facts(self) -> StandupFacts:
        since = clock.now() - STANDUP_LOOKBACK
        mine = self._my_tasks()
        ongoing = replace(mine, active_projects_only=True)
        updates = WorkUpdateRepository(self._db).search(
            WorkUpdateFilter(user_id=self._actor.id, since=since, project_ids=mine.project_ids)
        )
        return StandupFacts(
            since=since,
            completed=self._summaries(replace(mine, completed_since=since)),
            work_updates=list(reversed(updates)),
            in_progress=self._summaries(replace(ongoing, statuses=[TaskStatus.IN_PROGRESS])),
            blocked=self._summaries(replace(ongoing, statuses=[TaskStatus.BLOCKED])),
        )

    def _my_tasks(self) -> TaskFilter:
        """Tasks assigned to the actor in projects they still belong to (admins: all)."""
        project_ids = (
            None
            if self._actor.is_admin
            else ProjectRepository(self._db).member_project_ids(self._actor.id)
        )
        return TaskFilter(project_ids=project_ids, assignee_id=self._actor.id, limit=MAX_PAGE_SIZE)

    def _summaries(self, criteria: TaskFilter) -> list[TaskSummary]:
        return [TaskSummary.model_validate(task) for task in self._tasks.search(criteria)]


def plain_standup(facts: StandupFacts) -> str:
    """A no-AI draft with the same facts, used when the language model is unavailable."""
    yesterday = [f"- Completed {task_line(task)}" for task in facts.completed] + [
        f"- {update.content}" for update in facts.work_updates
    ]
    today = [f"- {task_line(task)}" for task in facts.in_progress]
    blockers = [f"- {task_line(task)}" for task in facts.blocked]
    return "\n".join(
        [
            "**Yesterday**",
            *(yesterday or [NOTHING]),
            "",
            "**Today**",
            *(today or [NOTHING]),
            "",
            "**Blockers**",
            *(blockers or [NOTHING]),
        ]
    )
