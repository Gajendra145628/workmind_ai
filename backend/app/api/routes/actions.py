from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.models.conversation import PendingAction
from app.schemas.chat import PendingActionRead
from app.services.pending_action_service import PendingActionService

router = APIRouter(prefix="/actions", tags=["actions"])


@router.post("/{action_id}/confirm", response_model=PendingActionRead)
def confirm_action(action_id: int, user: CurrentUser, db: DbSession) -> PendingAction:
    """Apply a change the assistant proposed. Every task rule is checked again at this point.

    409 if the action was already confirmed or rejected; 404 if it isn't yours.
    """
    return PendingActionService(db, user).confirm(action_id)


@router.post("/{action_id}/reject", response_model=PendingActionRead)
def reject_action(action_id: int, user: CurrentUser, db: DbSession) -> PendingAction:
    """Discard a proposed change. Nothing is modified."""
    return PendingActionService(db, user).reject(action_id)
