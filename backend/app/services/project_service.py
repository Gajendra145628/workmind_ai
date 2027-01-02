from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.models.project import Project, ProjectMember, ProjectRole
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.repositories.task_repository import TaskRepository
from app.schemas.project import MemberAdd, ProjectCreate, ProjectUpdate, ensure_dates_ordered
from app.services import audit_service
from app.services.changes import apply_changes
from app.services.project_access import ProjectAccess


class ProjectService:
    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._access = ProjectAccess(db, actor)
        self._projects = ProjectRepository(db)

    def create(self, data: ProjectCreate) -> Project:
        if not self._actor.can_manage_projects:
            raise PermissionDeniedError("Only project managers and admins can create projects")
        project = Project(**data.model_dump(), created_by=self._actor.id)
        self._db.add(project)
        self._db.flush()
        self._db.add(
            ProjectMember(
                project_id=project.id, user_id=self._actor.id, project_role=ProjectRole.MANAGER
            )
        )
        self._audit("project.created", project.id, {"name": project.name})
        self._db.commit()
        return project

    def list_visible(self, *, include_archived: bool = False) -> list[Project]:
        if self._actor.is_admin:
            return self._projects.list_all(include_archived=include_archived)
        return self._projects.list_for_member(self._actor.id, include_archived=include_archived)

    def get(self, project_id: int) -> Project:
        return self._access.viewable_project(project_id)

    def update(self, project_id: int, changes: ProjectUpdate) -> Project:
        project = self._access.writable_managed_project(project_id)
        values = changes.changes()
        _ensure_valid_dates(project, values)
        diff = apply_changes(project, values)
        if diff:
            self._audit("project.updated", project.id, diff)
            self._db.commit()
        return project

    def archive(self, project_id: int) -> Project:
        project = self._access.managed_project(project_id)
        if project.is_archived:
            raise ConflictError(f"Project {project_id} is already archived")
        project.archived_at = clock.now()
        self._audit("project.archived", project.id, {})
        self._db.commit()
        return project

    def restore(self, project_id: int) -> Project:
        """Make an archived project editable again. Tasks archived on their own stay archived."""
        project = self._access.managed_project(project_id)
        if not project.is_archived:
            raise ConflictError(f"Project {project_id} is not archived")
        project.archived_at = None
        self._audit("project.restored", project.id, {})
        self._db.commit()
        return project

    def list_members(self, project_id: int) -> list[ProjectMember]:
        self._access.viewable_project(project_id)
        return self._projects.list_members(project_id)

    def add_member(self, project_id: int, data: MemberAdd) -> ProjectMember:
        self._access.writable_managed_project(project_id)
        user = self._active_user(data.user_id)
        if self._projects.find_membership(project_id, user.id) is not None:
            raise ConflictError("User is already a member of this project")
        _ensure_can_hold(user, data.project_role)
        member = ProjectMember(
            project_id=project_id, user_id=user.id, project_role=data.project_role
        )
        self._db.add(member)
        self._audit(
            "project.member_added",
            project_id,
            {"user_id": user.id, "project_role": data.project_role.value},
        )
        self._db.commit()
        return member

    def change_member_role(self, project_id: int, user_id: int, role: ProjectRole) -> ProjectMember:
        self._access.writable_managed_project(project_id)
        member = self._member(project_id, user_id)
        if member.project_role == role:
            return member
        _ensure_can_hold(member.user, role)
        self._ensure_not_last_manager(member)
        details = {"user_id": user_id, "from": member.project_role.value, "to": role.value}
        member.project_role = role
        self._audit("project.member_role_changed", project_id, details)
        self._db.commit()
        return member

    def remove_member(self, project_id: int, user_id: int) -> None:
        self._access.writable_managed_project(project_id)
        member = self._member(project_id, user_id)
        self._ensure_removable(member)
        self._db.delete(member)
        self._audit("project.member_removed", project_id, {"user_id": user_id})
        self._db.commit()

    def _member(self, project_id: int, user_id: int) -> ProjectMember:
        member = self._projects.find_membership(project_id, user_id)
        if member is None:
            raise NotFoundError("User is not a member of this project")
        return member

    def _ensure_not_last_manager(self, member: ProjectMember) -> None:
        if not member.is_manager:
            return
        if not self._projects.has_other_manager(member.project_id, member.user_id):
            raise BusinessRuleError("Cannot remove the last manager of a project")

    def _ensure_removable(self, member: ProjectMember) -> None:
        self._ensure_not_last_manager(member)
        open_tasks = TaskRepository(self._db).count_open_assigned(member.project_id, member.user_id)
        if open_tasks:
            raise BusinessRuleError(
                f"Reassign or complete this member's {open_tasks} open task(s) first"
            )

    def _active_user(self, user_id: int) -> User:
        user = self._db.get(User, user_id)
        if user is None or not user.is_active:
            raise NotFoundError(f"User {user_id} not found")
        return user

    def _audit(self, action: str, project_id: int, details: dict) -> None:
        audit_service.record(
            self._db,
            actor_id=self._actor.id,
            action=action,
            entity_type="project",
            entity_id=project_id,
            details=details,
        )


def _ensure_can_hold(user: User, role: ProjectRole) -> None:
    if role == ProjectRole.MANAGER and not user.can_manage_projects:
        raise BusinessRuleError("Only project managers or admins can be project MANAGER")


def _ensure_valid_dates(project: Project, values: dict) -> None:
    start = values.get("start_date", project.start_date)
    target = values.get("target_date", project.target_date)
    try:
        ensure_dates_ordered(start, target)
    except ValueError as exc:
        raise BusinessRuleError(str(exc)) from exc
