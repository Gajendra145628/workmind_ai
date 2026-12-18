from fastapi import APIRouter

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.schemas.user import UserAdminUpdate, UserRead
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


@router.get("", response_model=list[UserRead])
def list_users(_: AdminUser, db: DbSession) -> list[UserRead]:
    return [UserRead.model_validate(u) for u in user_service.list_users(db)]


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int, changes: UserAdminUpdate, admin: AdminUser, db: DbSession
) -> UserRead:
    user = user_service.admin_update(db, actor=admin, user_id=user_id, changes=changes)
    return UserRead.model_validate(user)
