from fastapi import APIRouter

from app.api.deps import AdminUser, CurrentUser, DbSession, ManagerUser
from app.schemas.user import UserAdminUpdate, UserRead, UserSummary
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


@router.get("", response_model=list[UserRead])
def list_users(_: AdminUser, db: DbSession) -> list[UserRead]:
    return [UserRead.model_validate(u) for u in user_service.list_users(db)]


@router.get("/directory", response_model=list[UserSummary])
def user_directory(_: ManagerUser, db: DbSession) -> list[UserSummary]:
    """Active users (name, email and role), so managers can add people to their projects."""
    return [UserSummary.model_validate(u) for u in user_service.list_active_users(db)]


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int, changes: UserAdminUpdate, admin: AdminUser, db: DbSession
) -> UserRead:
    user = user_service.admin_update(db, actor=admin, user_id=user_id, changes=changes)
    return UserRead.model_validate(user)
