"""The assistant's tools: thin wrappers over the application services.

A `Toolbox` is built per request and bound to the signed-in user, so the model can never act
as anyone else. Tools about the whole company are offered to admins only. Read tools run
immediately. Write tools only
*propose* a change (see `PendingActionService`); the user confirms it in the UI.

Tool failures (no access, invalid arguments, a rule violation) are returned to the model as
`{"error": ...}` so it can explain the problem instead of failing the whole turn.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient
from app.ai.messages import ToolCall, ToolResultMessage, ToolSpec
from app.ai.tool_schema import tool_parameters
from app.core import clock
from app.core.errors import AppError
from app.kb.runtime import KnowledgeBase
from app.models.task import Task, TaskStatus
from app.models.user import User
from app.repositories.task_repository import TaskFilter
from app.schemas.document import QUERY_MAX_LENGTH, SearchResult
from app.schemas.meeting import MEETING_NOTES_MAX_LENGTH, MEETING_TITLE_MAX_LENGTH, MeetingCreate
from app.schemas.task import NOTE_MAX_LENGTH, StatusChange, TaskListParams
from app.services import user_service
from app.services.company_service import CompanyService
from app.services.meeting_service import MeetingService
from app.services.metrics_service import MetricsService
from app.services.pending_action_service import PendingActionService
from app.services.project_service import ProjectService
from app.services.rag_service import retrieve_relevant
from app.services.report_service import ReportService
from app.services.search_service import SearchService
from app.services.task_service import TaskService

TASK_RESULT_LIMIT = 50
AWAITING_CONFIRMATION = "awaiting_user_confirmation"
MEETING_NOT_SAVED = (
    "Not saved. To turn these action items into tasks, submit the notes on the Meetings page."
)


# --- argument models (their JSON schemas are what the model sees) --------------------------------


class SearchDocumentsArgs(BaseModel):
    query: str = Field(min_length=1, max_length=QUERY_MAX_LENGTH, description="What to look for")
    project_id: int | None = Field(default=None, description="Limit to one project")


class MyTasksArgs(BaseModel):
    status: list[TaskStatus] | None = Field(default=None, description="Only these statuses")
    overdue: bool = Field(default=False, description="Only open tasks past their due date")


class ProjectTasksArgs(MyTasksArgs):
    project_id: int
    assignee_id: int | None = Field(default=None, description="Only tasks assigned to this user")


class AllTasksArgs(MyTasksArgs):
    assignee_id: int | None = Field(default=None, description="Only tasks assigned to this user")
    unassigned: bool = Field(default=False, description="Only tasks nobody is assigned to")


class NoArgs(BaseModel):
    pass


class ProjectArgs(BaseModel):
    project_id: int


class MeetingNotesArgs(BaseModel):
    project_id: int
    title: str = Field(min_length=1, max_length=MEETING_TITLE_MAX_LENGTH)
    notes: str = Field(
        min_length=1, max_length=MEETING_NOTES_MAX_LENGTH, description="The notes, verbatim"
    )


class TaskStatusArgs(BaseModel):
    task_id: int
    status: TaskStatus
    note: str | None = Field(
        default=None, max_length=NOTE_MAX_LENGTH, description="Required when status is BLOCKED"
    )


class TaskUpdateArgs(BaseModel):
    task_id: int
    content: str = Field(min_length=1, max_length=NOTE_MAX_LENGTH, description="Progress note")


# --- toolbox -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolContext:
    """Everything a tool may use, fixed for the whole request."""

    db: Session
    user: User
    kb: KnowledgeBase
    llm: LLMClient
    conversation_id: int | None = None


@dataclass(frozen=True)
class ToolDefinition:
    """A tool as the model sees it (name, description, argument schema) plus its handler."""

    name: str
    description: str
    arguments: type[BaseModel]
    handler: Callable[["Toolbox", Any], dict[str, Any]]
    admin_only: bool = False

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, tool_parameters(self.arguments))

    def is_offered_to(self, user: User) -> bool:
        return user.is_admin or not self.admin_only


@dataclass
class Toolbox:
    """The tools for one turn, bound to one user. Collects the document sources found and the
    actions proposed, so the answer can list them."""

    context: ToolContext
    sources: list[SearchResult] = field(default_factory=list)
    action_ids: list[int] = field(default_factory=list)

    @property
    def specs(self) -> tuple[ToolSpec, ...]:
        user = self.context.user
        return tuple(tool.spec for tool in TOOL_DEFINITIONS if tool.is_offered_to(user))

    def run(self, call: ToolCall) -> ToolResultMessage:
        return ToolResultMessage(tool_name=call.name, result=self._result_of(call))

    def _result_of(self, call: ToolCall) -> dict[str, Any]:
        tool = TOOLS_BY_NAME.get(call.name)
        if tool is None or not tool.is_offered_to(self.context.user):
            return {"error": f"Unknown tool '{call.name}'"}
        try:
            return tool.handler(self, tool.arguments.model_validate(call.arguments))
        except ValidationError as exc:
            return {"error": f"Invalid arguments: {_first_problem(exc)}"}
        except AppError as exc:
            return {"error": exc.message}

    # --- read tools -------------------------------------------------------------------------

    def _search_documents(self, args: SearchDocumentsArgs) -> dict[str, Any]:
        ctx = self.context
        search = SearchService(ctx.db, ctx.user, ctx.kb)
        results = retrieve_relevant(search, args.query, args.project_id)
        if not results:
            return {"sources": [], "note": "No relevant documents found."}
        return {"sources": [self._numbered_source(result) for result in results]}

    def _my_tasks(self, args: MyTasksArgs) -> dict[str, Any]:
        params = TaskListParams(status=args.status, overdue=args.overdue, limit=TASK_RESULT_LIMIT)
        tasks = TaskService(self.context.db, self.context.user).list_mine(params)
        return {"tasks": [_task_row(task, {self.context.user.id: "you"}) for task in tasks]}

    def _project_tasks(self, args: ProjectTasksArgs) -> dict[str, Any]:
        ctx = self.context
        params = TaskListParams(
            status=args.status,
            overdue=args.overdue,
            assignee_id=args.assignee_id,
            limit=TASK_RESULT_LIMIT,
        )
        tasks = TaskService(ctx.db, ctx.user).list_for_project(args.project_id, params)
        names = self._member_names(args.project_id)
        members = [{"user_id": user_id, "name": name} for user_id, name in names.items()]
        return {"tasks": [_task_row(task, names) for task in tasks], "members": members}

    def _people(self, _args: NoArgs) -> dict[str, Any]:
        workloads = CompanyService(self.context.db, self.context.user).workloads()
        return {"people": [person.model_dump(mode="json") for person in workloads]}

    def _all_tasks(self, args: AllTasksArgs) -> dict[str, Any]:
        ctx = self.context
        criteria = TaskFilter(
            statuses=args.status,
            assignee_id=args.assignee_id,
            unassigned_only=args.unassigned,
            overdue_as_of=clock.today() if args.overdue else None,
            limit=TASK_RESULT_LIMIT,
        )
        tasks, total = CompanyService(ctx.db, ctx.user).find_tasks(criteria)
        names = {user.id: user.full_name for user in user_service.list_users(ctx.db)}
        projects = {p.id: p.name for p in ProjectService(ctx.db, ctx.user).list_visible()}
        rows = [{**_task_row(task, names), "project": projects[task.project_id]} for task in tasks]
        return {"total": total, "shown": len(rows), "tasks": rows}

    def _project_metrics(self, args: ProjectArgs) -> dict[str, Any]:
        metrics = MetricsService(self.context.db, self.context.user).project_metrics(
            args.project_id
        )
        return metrics.model_dump(mode="json")

    def _project_report(self, args: ProjectArgs) -> dict[str, Any]:
        ctx = self.context
        report = ReportService(ctx.db, ctx.user, ctx.llm).project_report(args.project_id)
        return report.model_dump(mode="json", exclude={"generated_at"})

    def _summarize_meeting(self, args: MeetingNotesArgs) -> dict[str, Any]:
        ctx = self.context
        notes = MeetingCreate(title=args.title, notes=args.notes)
        analysis = MeetingService(ctx.db, ctx.user, ctx.llm).analyze(args.project_id, notes)
        return {**analysis.model_dump(mode="json"), "note": MEETING_NOT_SAVED}

    # --- write tools (proposals only) -------------------------------------------------------

    def _propose_status(self, args: TaskStatusArgs) -> dict[str, Any]:
        change = StatusChange(status=args.status, note=args.note)
        action = self._actions().propose_status_change(
            args.task_id, change, self.context.conversation_id
        )
        return self._proposed(action.id, action.summary)

    def _propose_task_update(self, args: TaskUpdateArgs) -> dict[str, Any]:
        action = self._actions().propose_work_update(
            args.task_id, args.content, self.context.conversation_id
        )
        return self._proposed(action.id, action.summary)

    # --- helpers ----------------------------------------------------------------------------

    def _actions(self) -> PendingActionService:
        return PendingActionService(self.context.db, self.context.user)

    def _proposed(self, action_id: int, summary: str) -> dict[str, Any]:
        self.action_ids.append(action_id)
        return {"pending_action_id": action_id, "summary": summary, "status": AWAITING_CONFIRMATION}

    def _numbered_source(self, result: SearchResult) -> dict[str, Any]:
        """Number sources across every search in the turn; a repeated chunk keeps its number."""
        chunk_ids = [source.chunk_id for source in self.sources]
        if result.chunk_id not in chunk_ids:
            self.sources.append(result)
            chunk_ids.append(result.chunk_id)
        return {
            "number": chunk_ids.index(result.chunk_id) + 1,
            "document": result.document_name,
            "page": result.page,
            "section": result.section,
            "text": result.text,
        }

    def _member_names(self, project_id: int) -> dict[int, str]:
        members = ProjectService(self.context.db, self.context.user).list_members(project_id)
        return {member.user_id: member.user.full_name for member in members}


TOOL_DEFINITIONS = (
    ToolDefinition(
        "search_project_documents",
        "Search the documents of projects the user can read. Returns numbered sources; "
        "cite them in the answer as [n].",
        SearchDocumentsArgs,
        Toolbox._search_documents,
    ),
    ToolDefinition(
        "get_my_tasks",
        "List tasks assigned to the user, across all their projects.",
        MyTasksArgs,
        Toolbox._my_tasks,
    ),
    ToolDefinition(
        "get_project_tasks",
        "List the tasks of one project, optionally filtered.",
        ProjectTasksArgs,
        Toolbox._project_tasks,
    ),
    ToolDefinition(
        "list_people",
        "Every user in the company with their role, projects and exact open, blocked, overdue and "
        "completed task counts. Use it to compare workloads, or to find a person's user_id.",
        NoArgs,
        Toolbox._people,
        admin_only=True,
    ),
    ToolDefinition(
        "get_all_tasks",
        "List tasks across every active project, optionally for one person, unassigned, by status "
        "or overdue. `total` is the exact number of matches; `tasks` may show only the first ones.",
        AllTasksArgs,
        Toolbox._all_tasks,
        admin_only=True,
    ),
    ToolDefinition(
        "get_project_metrics",
        "Task counts, completion percentage, and blocked/overdue/due-soon tasks for one project.",
        ProjectArgs,
        Toolbox._project_metrics,
    ),
    ToolDefinition(
        "generate_project_report",
        "A status report for one project: exact metrics plus a written summary.",
        ProjectArgs,
        Toolbox._project_report,
    ),
    ToolDefinition(
        "summarize_meeting",
        "Summarize meeting notes the user pasted: decisions, action items with owners and due "
        "dates, risks and open questions. Does not save anything or create tasks.",
        MeetingNotesArgs,
        Toolbox._summarize_meeting,
    ),
    ToolDefinition(
        "update_task_status",
        "Propose changing a task's status. Nothing changes until the user confirms it in the app.",
        TaskStatusArgs,
        Toolbox._propose_status,
    ),
    ToolDefinition(
        "add_task_update",
        "Propose adding a progress note to a task. Nothing is saved until the user confirms it "
        "in the app.",
        TaskUpdateArgs,
        Toolbox._propose_task_update,
    ),
)
TOOLS_BY_NAME = {tool.name: tool for tool in TOOL_DEFINITIONS}
TOOL_SPECS = tuple(tool.spec for tool in TOOL_DEFINITIONS)


def _task_row(task: Task, names: dict[int, str]) -> dict[str, Any]:
    return {
        "id": task.id,
        "project_id": task.project_id,
        "title": task.title,
        "status": task.status.value,
        "priority": task.priority.value,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "is_overdue": task.is_overdue,
        "assignee": names.get(task.assignee_id) if task.assignee_id else None,
    }


def _first_problem(exc: ValidationError) -> str:
    error = exc.errors()[0]
    location = ".".join(str(part) for part in error["loc"])
    return f"{location}: {error['msg']}" if location else error["msg"]
