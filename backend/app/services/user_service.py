from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationError, BusinessRuleError, ConflictError, NotFoundError
from app.core.security import hash_password, verify_dummy_password, verify_password
from app.models.user import MANAGING_ROLES, Role, User
from app.repositories.project_repository import ProjectRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserAdminUpdate, UserCreate
from app.services import audit_service

INVALID_CREDENTIALS = "Incorrect email or password"
EMAIL_TAKEN = "A user with this email already exists"


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def get_by_email(db: Session, email: str) -> User | None:
    return UserRepository(db).find_by_email(_normalize_email(email))


def get_by_id(db: Session, user_id: int) -> User:
    user = UserRepository(db).find(user_id)
    if user is None:
        raise NotFoundError(f"User {user_id} not found")
    return user


def list_users(db: Session) -> list[User]:
    return UserRepository(db).list_all()


def list_active_users(db: Session) -> list[User]:
    """Name-sorted directory of people who can still sign in."""
    return UserRepository(db).list_active()


def register(db: Session, data: UserCreate, *, role: Role = Role.EMPLOYEE) -> User:
    """Create a user. Self-registration always uses EMPLOYEE; only admins/scripts pass a role."""
    email = _normalize_email(data.email)
    if get_by_email(db, email) is not None:
        raise ConflictError(EMAIL_TAKEN)
    user = User(
        email=email,
        full_name=data.full_name,
        password_hash=hash_password(data.password),
        role=role,
        is_active=True,
    )
    _insert(db, user)
    audit_service.record(
        db,
        actor_id=user.id,
        action="user.registered",
        entity_type="user",
        entity_id=user.id,
        details={"role": role.value},
    )
    db.commit()
    db.refresh(user)
    return user


def _insert(db: Session, user: User) -> None:
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:  # concurrent registration with the same email
        db.rollback()
        raise ConflictError(EMAIL_TAKEN) from exc


def authenticate(db: Session, email: str, password: str) -> User:
    """Return the user for valid credentials. Inactive users cannot log in.

    Every failure raises the same error, so callers can't reveal which emails exist.
    """
    user = get_by_email(db, email)
    if user is None:
        verify_dummy_password(password)  # keep timing similar to the "wrong password" path
        raise AuthenticationError(INVALID_CREDENTIALS)
    if not verify_password(password, user.password_hash) or not user.is_active:
        raise AuthenticationError(INVALID_CREDENTIALS)
    return user


def admin_update(db: Session, *, actor: User, user_id: int, changes: UserAdminUpdate) -> User:
    target = get_by_id(db, user_id)
    if target.id == actor.id:
        _ensure_no_self_lockout(changes)
    _ensure_projects_keep_a_manager(db, target, changes)
    diff = _apply_admin_changes(target, changes)
    if diff:
        details = {**diff, **_drop_manager_rights(db, target)}
        audit_service.record(
            db,
            actor_id=actor.id,
            action="user.updated",
            entity_type="user",
            entity_id=target.id,
            details=details,
        )
        db.commit()
        db.refresh(target)
    return target


def _ensure_projects_keep_a_manager(db: Session, target: User, changes: UserAdminUpdate) -> None:
    """Refuse a demotion or deactivation that would leave a project without a working manager."""
    if _keeps_manager_rights(target, changes):
        return
    names = ProjectRepository(db).names_managed_only_by(target.id)
    if names:
        raise BusinessRuleError(
            f"{target.full_name} is the only manager of {', '.join(names)}. "
            "Choose another manager first."
        )


def _keeps_manager_rights(target: User, changes: UserAdminUpdate) -> bool:
    role = changes.role or target.role
    is_active = target.is_active if changes.is_active is None else changes.is_active
    return is_active and role in MANAGING_ROLES


def _drop_manager_rights(db: Session, target: User) -> dict[str, list[int]]:
    """Employees and deactivated users can't manage projects, so their MANAGER roles end."""
    if target.can_manage_projects and target.is_active:
        return {}
    project_ids = ProjectRepository(db).demote_manager(target.id)
    return {"no_longer_manages": project_ids} if project_ids else {}


def _ensure_no_self_lockout(changes: UserAdminUpdate) -> None:
    """An admin may not demote or deactivate themselves, so there is always an admin left."""
    if changes.role is not None and changes.role != Role.ADMIN:
        raise BusinessRuleError("Admins cannot change their own role")
    if changes.is_active is False:
        raise BusinessRuleError("Admins cannot deactivate themselves")


def _apply_admin_changes(target: User, changes: UserAdminUpdate) -> dict[str, dict[str, object]]:
    """Apply real changes to `target` and return them as {field: {from, to}} for the audit log."""
    diff: dict[str, dict[str, object]] = {}
    if changes.role is not None and changes.role != target.role:
        diff["role"] = {"from": target.role.value, "to": changes.role.value}
        target.role = changes.role
    if changes.is_active is not None and changes.is_active != target.is_active:
        diff["is_active"] = {"from": target.is_active, "to": changes.is_active}
        target.is_active = changes.is_active
    return diff
