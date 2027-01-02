"""Project-level authorization, shared by every service that touches project data.

Rules:
- Admins can see and manage every project.
- Members can see their projects; non-members get NotFound (we don't reveal that it exists).
- Only project MANAGER members (or admins) can manage a project.
- Archived projects are read-only.
"""

from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError, PermissionDeniedError
from app.models.project import Project
from app.models.user import User
from app.repositories.project_repository import ProjectRepository


class ProjectAccess:
    def __init__(self, db: Session, user: User) -> None:
        self._user = user
        self._projects = ProjectRepository(db)

    def viewable_project(self, project_id: int) -> Project:
        project = self._projects.find(project_id)
        if project is None or not self._is_member_or_admin(project_id):
            raise NotFoundError(f"Project {project_id} not found")
        return project

    def managed_project(self, project_id: int) -> Project:
        project = self.viewable_project(project_id)
        if not self.is_manager(project_id):
            raise PermissionDeniedError("Only project managers can do this")
        return project

    def writable_managed_project(self, project_id: int) -> Project:
        project = self.managed_project(project_id)
        ensure_not_archived(project)
        return project

    def is_manager(self, project_id: int) -> bool:
        if self._user.is_admin:
            return True
        membership = self._projects.find_membership(project_id, self._user.id)
        return membership is not None and membership.is_manager

    def _is_member_or_admin(self, project_id: int) -> bool:
        if self._user.is_admin:
            return True
        return self._projects.find_membership(project_id, self._user.id) is not None


def ensure_not_archived(project: Project) -> None:
    if project.is_archived:
        raise BusinessRuleError(f"Project {project.id} is archived and read-only")
