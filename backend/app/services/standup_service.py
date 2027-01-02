"""Daily stand-ups: a short text to read aloud, drafted from the user's own activity.

The draft is never stored by itself: the user reviews and edits it, then saves it with
`save`, which keeps one stand-up per user per day (saving again replaces that day's text).
If the language model is unavailable, the draft falls back to a plain template built from
the same facts, so the feature keeps working without AI.
"""

from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMRequest
from app.ai.work_prompts import STANDUP_SYSTEM_PROMPT, build_standup_prompt, spoken_day
from app.core import clock
from app.core.errors import LLMUnavailableError
from app.models.standup import Standup
from app.models.user import User
from app.repositories.standup_repository import StandupRepository
from app.schemas.report import StandupCreate, StandupDraft, StandupFacts, StandupTask
from app.services.standup_facts import StandupFactsReader

RECENT_STANDUPS_LIMIT = 14


class StandupService:
    def __init__(self, db: Session, actor: User, llm: LLMClient) -> None:
        self._db = db
        self._actor = actor
        self._llm = llm
        self._standups = StandupRepository(db)

    def draft(self) -> StandupDraft:
        facts = StandupFactsReader(self._db, self._actor).read()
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


def plain_standup(facts: StandupFacts) -> str:
    """A no-AI draft with the same facts, used when the language model is unavailable."""
    return "\n\n".join([_done(facts), _plan(facts), _blockers(facts)])


def _done(facts: StandupFacts) -> str:
    since = f"Since {spoken_day(facts.since.date())}"
    if not facts.completed and not facts.work_updates:
        return f"{since}, I have no finished work to report."
    finished = f"{since}, I finished {_names(facts.completed)}." if facts.completed else f"{since}:"
    notes = [f"{note.task_title or note.project}: {note.content}" for note in facts.work_updates]
    return "\n".join([finished, *notes])


def _plan(facts: StandupFacts) -> str:
    if facts.in_progress:
        return f"Today I'm working on {_names(facts.in_progress)}."
    if facts.up_next:
        return f"Next, I plan to start {_names(facts.up_next)}."
    return "I have no open tasks for today."


def _blockers(facts: StandupFacts) -> str:
    if not facts.blocked:
        return "Nothing is blocking me."
    reasons = [
        f"{task.title}: {task.status_note}" if task.status_note else task.title
        for task in facts.blocked
    ]
    return "\n".join(["I'm blocked on:", *reasons])


def _names(tasks: Sequence[StandupTask]) -> str:
    """Like "A, B and C"."""
    *others, last = [f"{task.title} in {task.project}" for task in tasks]
    return f"{', '.join(others)} and {last}" if others else last
