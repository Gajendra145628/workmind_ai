"""Project status reports: numbers from SQL, prose from the language model.

The metrics are always returned. If the model is unavailable the report still comes back,
with `narrative` set to null and the reason in `narrative_error`, so an AI outage never hides
the numbers.
"""

from datetime import timedelta

from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMRequest
from app.ai.work_prompts import REPORT_SYSTEM_PROMPT, ReportContext, build_report_prompt
from app.core import clock
from app.core.errors import LLMUnavailableError
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.repositories.work_update_repository import WorkUpdateFilter, WorkUpdateRepository
from app.schemas.metrics import ProjectMetrics
from app.schemas.report import ProjectReport
from app.services.metrics_service import MetricsService
from app.services.project_access import ProjectAccess

REPORT_UPDATES_WINDOW = timedelta(days=7)
REPORT_UPDATES_LIMIT = 30
UNKNOWN_AUTHOR = "Someone"


class ReportService:
    def __init__(self, db: Session, actor: User, llm: LLMClient) -> None:
        self._db = db
        self._actor = actor
        self._llm = llm

    def project_report(self, project_id: int) -> ProjectReport:
        project = ProjectAccess(self._db, self._actor).viewable_project(project_id)
        metrics = MetricsService(self._db, self._actor).project_metrics(project_id)
        context = ReportContext(project.name, metrics, self._recent_updates(project_id))
        request = LLMRequest(system=REPORT_SYSTEM_PROMPT, prompt=build_report_prompt(context))
        try:
            narrative = self._llm.generate(request)
        except LLMUnavailableError as exc:
            return _report(metrics, narrative=None, error=exc.message)
        return _report(metrics, narrative=narrative, error=None)

    def _recent_updates(self, project_id: int) -> list[str]:
        """Last week's work updates, oldest first, each prefixed with its author."""
        updates = WorkUpdateRepository(self._db).search(
            WorkUpdateFilter(
                project_ids=[project_id],
                since=clock.now() - REPORT_UPDATES_WINDOW,
                limit=REPORT_UPDATES_LIMIT,
            )
        )
        members = ProjectRepository(self._db).list_members(project_id)
        names = {member.user_id: member.user.full_name for member in members}
        return [
            f"{names.get(update.user_id, UNKNOWN_AUTHOR)}: {update.content}"
            for update in reversed(updates)
        ]


def _report(metrics: ProjectMetrics, *, narrative: str | None, error: str | None) -> ProjectReport:
    return ProjectReport(
        metrics=metrics, narrative=narrative, narrative_error=error, generated_at=clock.now()
    )
