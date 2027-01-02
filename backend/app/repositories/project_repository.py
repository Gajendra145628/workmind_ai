from collections import defaultdict

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from app.models.project import Project, ProjectMember, ProjectRole
from app.models.user import User


class ProjectRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find(self, project_id: int) -> Project | None:
        return self._db.get(Project, project_id)

    def find_membership(self, project_id: int, user_id: int) -> ProjectMember | None:
        return self._db.get(ProjectMember, (project_id, user_id))

    def list_all(self, *, include_archived: bool) -> list[Project]:
        query = select(Project)
        if not include_archived:
            query = query.where(Project.archived_at.is_(None))
        return list(self._db.scalars(query.order_by(Project.name, Project.id)))

    def list_for_member(self, user_id: int, *, include_archived: bool) -> list[Project]:
        query = select(Project).join(ProjectMember).where(ProjectMember.user_id == user_id)
        if not include_archived:
            query = query.where(Project.archived_at.is_(None))
        return list(self._db.scalars(query.order_by(Project.name, Project.id)))

    def list_members(self, project_id: int) -> list[ProjectMember]:
        query = (
            select(ProjectMember)
            .where(ProjectMember.project_id == project_id)
            .order_by(ProjectMember.created_at, ProjectMember.user_id)
        )
        return list(self._db.scalars(query))

    def active_names_by_member(self) -> dict[int, list[str]]:
        """The names of the projects each user belongs to, without archived ones."""
        query = (
            select(ProjectMember.user_id, Project.name)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(Project.archived_at.is_(None))
            .order_by(Project.name, Project.id)
        )
        names: dict[int, list[str]] = defaultdict(list)
        for user_id, name in self._db.execute(query).tuples():
            names[user_id].append(name)
        return names

    def has_other_manager(self, project_id: int, user_id: int) -> bool:
        """Whether someone else who can still sign in manages the project."""
        query = _managed_by_others(user_id).where(ProjectMember.project_id == project_id)
        return self._db.scalar(query.limit(1)) is not None

    def names_managed_only_by(self, user_id: int) -> list[str]:
        """Active projects this user manages without another manager who can still sign in."""
        query = (
            select(Project.name)
            .join(ProjectMember)
            .where(
                ProjectMember.user_id == user_id,
                ProjectMember.project_role == ProjectRole.MANAGER,
                Project.archived_at.is_(None),
                Project.id.not_in(_managed_by_others(user_id)),
            )
            .order_by(Project.name, Project.id)
        )
        return list(self._db.scalars(query))

    def demote_manager(self, user_id: int) -> list[int]:
        """Make the user a plain member wherever they are MANAGER; returns those project ids."""
        query = (
            update(ProjectMember)
            .where(
                ProjectMember.user_id == user_id,
                ProjectMember.project_role == ProjectRole.MANAGER,
            )
            .values(project_role=ProjectRole.MEMBER)
            .returning(ProjectMember.project_id)
        )
        return sorted(self._db.scalars(query))

    def member_project_ids(self, user_id: int) -> list[int]:
        query = select(ProjectMember.project_id).where(ProjectMember.user_id == user_id)
        return list(self._db.scalars(query))


def _managed_by_others(user_id: int) -> Select[tuple[int]]:
    """Ids of projects with an active manager other than this user."""
    return (
        select(ProjectMember.project_id)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_role == ProjectRole.MANAGER,
            ProjectMember.user_id != user_id,
            User.is_active.is_(True),
        )
    )
