from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient
from app.ai.runtime import get_llm
from app.core.config import get_settings
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.security import InvalidTokenError, decode_access_token
from app.db.session import get_db, get_sessionmaker
from app.kb.runtime import KnowledgeBase, get_knowledge_base
from app.models.user import Role, User
from app.services.ingestion_service import IngestionService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{get_settings().api_prefix}/auth/login")

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(db: DbSession, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (InvalidTokenError, KeyError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired token") from exc

    user = db.get(User, user_id)
    # Role and active status are always read from the DB, never trusted from the token, so a
    # demotion or deactivation takes effect immediately.
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid or expired token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[User], User]:
    allowed = frozenset(roles)

    def _check(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise PermissionDeniedError("You do not have permission to perform this action")
        return user

    return _check


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
ManagerUser = Annotated[User, Depends(require_roles(Role.PROJECT_MANAGER, Role.ADMIN))]


# --- knowledge base -----------------------------------------------------------------------------

KnowledgeBaseDep = Annotated[KnowledgeBase, Depends(get_knowledge_base)]
IngestionRunner = Callable[[int], None]


def run_ingestion_in_new_session(document_id: int) -> None:
    """Background ingestion uses its own session: the request's session is closed by then."""
    with get_sessionmaker()() as db:
        IngestionService(db, get_knowledge_base()).ingest(document_id)


def get_ingestion_runner() -> IngestionRunner:
    return run_ingestion_in_new_session


IngestionRunnerDep = Annotated[IngestionRunner, Depends(get_ingestion_runner)]


# --- language model -----------------------------------------------------------------------------

LLMDep = Annotated[LLMClient, Depends(get_llm)]
