from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, LLMDep
from app.repositories.task_repository import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.schemas.metrics import ProjectMetrics
from app.schemas.project import (
    MemberAdd,
    MemberRead,
    MemberRoleUpdate,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)
from app.schemas.report import ProjectReport
from app.schemas.task import (
    TaskCreate,
    TaskListParams,
    TaskRead,
    WorkUpdateCreate,
    WorkUpdateRead,
)
from app.services.metrics_service import MetricsService
from app.services.project_service import ProjectService
from app.services.report_service import ReportService
from app.services.task_service import TaskService
from app.services.work_update_service import WorkUpdateService

router = APIRouter(prefix="/projects", tags=["projects"])


# --- projects -----------------------------------------------------------------------------------


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, user: CurrentUser, db: DbSession) -> ProjectRead:
    """Project managers and admins only. The creator becomes the project's MANAGER."""
    return ProjectRead.model_validate(ProjectService(db, user).create(data))


@router.get("", response_model=list[ProjectRead])
def list_projects(
    user: CurrentUser, db: DbSession, include_archived: bool = False
) -> list[ProjectRead]:
    projects = ProjectService(db, user).list_visible(include_archived=include_archived)
    return [ProjectRead.model_validate(p) for p in projects]


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(project_id: int, user: CurrentUser, db: DbSession) -> ProjectRead:
    return ProjectRead.model_validate(ProjectService(db, user).get(project_id))


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: int, changes: ProjectUpdate, user: CurrentUser, db: DbSession
) -> ProjectRead:
    return ProjectRead.model_validate(ProjectService(db, user).update(project_id, changes))


@router.post("/{project_id}/archive", response_model=ProjectRead)
def archive_project(project_id: int, user: CurrentUser, db: DbSession) -> ProjectRead:
    return ProjectRead.model_validate(ProjectService(db, user).archive(project_id))


@router.post("/{project_id}/restore", response_model=ProjectRead)
def restore_project(project_id: int, user: CurrentUser, db: DbSession) -> ProjectRead:
    return ProjectRead.model_validate(ProjectService(db, user).restore(project_id))


# --- members ------------------------------------------------------------------------------------


@router.get("/{project_id}/members", response_model=list[MemberRead])
def list_members(project_id: int, user: CurrentUser, db: DbSession) -> list[MemberRead]:
    members = ProjectService(db, user).list_members(project_id)
    return [MemberRead.model_validate(m) for m in members]


@router.post(
    "/{project_id}/members", response_model=MemberRead, status_code=status.HTTP_201_CREATED
)
def add_member(project_id: int, data: MemberAdd, user: CurrentUser, db: DbSession) -> MemberRead:
    return MemberRead.model_validate(ProjectService(db, user).add_member(project_id, data))


@router.patch("/{project_id}/members/{user_id}", response_model=MemberRead)
def change_member_role(
    project_id: int, user_id: int, change: MemberRoleUpdate, user: CurrentUser, db: DbSession
) -> MemberRead:
    """Project managers only. A project always keeps at least one MANAGER."""
    service = ProjectService(db, user)
    member = service.change_member_role(project_id, user_id, change.project_role)
    return MemberRead.model_validate(member)


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(project_id: int, user_id: int, user: CurrentUser, db: DbSession) -> None:
    ProjectService(db, user).remove_member(project_id, user_id)


# --- tasks --------------------------------------------------------------------------------------


@router.post("/{project_id}/tasks", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(project_id: int, data: TaskCreate, user: CurrentUser, db: DbSession) -> TaskRead:
    return TaskRead.model_validate(TaskService(db, user).create(project_id, data))


@router.get("/{project_id}/tasks", response_model=list[TaskRead])
def list_project_tasks(
    project_id: int,
    params: Annotated[TaskListParams, Query()],
    user: CurrentUser,
    db: DbSession,
) -> list[TaskRead]:
    tasks = TaskService(db, user).list_for_project(project_id, params)
    return [TaskRead.model_validate(t) for t in tasks]


# --- work updates, metrics and reports ----------------------------------------------------------


@router.post(
    "/{project_id}/work-updates",
    response_model=WorkUpdateRead,
    status_code=status.HTTP_201_CREATED,
)
def add_work_update(
    project_id: int, data: WorkUpdateCreate, user: CurrentUser, db: DbSession
) -> WorkUpdateRead:
    return WorkUpdateRead.model_validate(WorkUpdateService(db, user).add(project_id, data))


@router.get("/{project_id}/work-updates", response_model=list[WorkUpdateRead])
def list_work_updates(
    project_id: int,
    user: CurrentUser,
    db: DbSession,
    user_id: int | None = None,
    since: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> list[WorkUpdateRead]:
    updates = WorkUpdateService(db, user).list_for_project(
        project_id, user_id=user_id, since=since, limit=limit
    )
    return [WorkUpdateRead.model_validate(u) for u in updates]


@router.get("/{project_id}/metrics", response_model=ProjectMetrics)
def project_metrics(project_id: int, user: CurrentUser, db: DbSession) -> ProjectMetrics:
    return MetricsService(db, user).project_metrics(project_id)


@router.post("/{project_id}/report", response_model=ProjectReport)
def project_report(project_id: int, user: CurrentUser, db: DbSession, llm: LLMDep) -> ProjectReport:
    """Metrics from the database plus an AI-written summary of them.

    The metrics are always returned. If the AI service is unavailable, `narrative` is null and
    `narrative_error` says why.
    """
    return ReportService(db, user, llm).project_report(project_id)
