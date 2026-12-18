from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.errors import AuthenticationError
from app.core.security import create_access_token
from app.schemas.user import Token, UserCreate, UserRead
from app.services import user_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(data: UserCreate, db: DbSession) -> UserRead:
    """Self-registration. New accounts are always EMPLOYEE; an admin can promote them later."""
    user = user_service.register(db, data)
    return UserRead.model_validate(user)


@router.post("/login", response_model=Token)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    """OAuth2 password flow: send `username` (the email) and `password` as form fields."""
    user = user_service.authenticate(db, form.username, form.password)
    if user is None:
        raise AuthenticationError("Incorrect email or password")
    settings = get_settings()
    return Token(
        access_token=create_access_token(user.id, {"role": user.role.value}),
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserRead.model_validate(user),
    )
