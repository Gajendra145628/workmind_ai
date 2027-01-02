"""Confirm-before-write for the assistant.

The assistant's write tools never change data. They call `propose_*`, which checks the change
is allowed *now* (same rules as the REST endpoints) and stores a pending action. The change
only happens when the owner confirms it, through the normal task services, so every rule and
audit entry still applies. Confirming twice, or confirming someone else's action, fails.
"""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models.conversation import ActionKind, ActionStatus, PendingAction
from app.models.user import User
from app.repositories.conversation_repository import PendingActionRepository
from app.schemas.task import StatusChange, WorkUpdateCreate
from app.services import audit_service
from app.services.task_service import TaskService
from app.services.work_update_service import WorkUpdateService

SUMMARY_MAX_LENGTH = 500


class PendingActionService:
    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._actions = PendingActionRepository(db)
        self._executors: dict[ActionKind, Callable[[PendingAction], None]] = {
            ActionKind.UPDATE_TASK_STATUS: self._apply_status_change,
            ActionKind.ADD_TASK_UPDATE: self._apply_work_update,
        }

    # --- proposals (staged in the caller's transaction, not committed) --------------------------

    def propose_status_change(
        self, task_id: int, change: StatusChange, conversation_id: int | None
    ) -> PendingAction:
        task = TaskService(self._db, self._actor).check_status_change(task_id, change)
        summary = f"Move task #{task.id} '{task.title}' from {task.status} to {change.status}"
        if change.note:
            summary += f" (note: {change.note})"
        payload = {"task_id": task.id, "status": change.status.value, "note": change.note}
        return self._stage(ActionKind.UPDATE_TASK_STATUS, payload, summary, conversation_id)

    def propose_work_update(
        self, task_id: int, content: str, conversation_id: int | None
    ) -> PendingAction:
        task = TaskService(self._db, self._actor).get_for_progress_update(task_id)
        payload = {"task_id": task.id, "project_id": task.project_id, "content": content}
        summary = f"Add a progress note to task #{task.id} '{task.title}': {content}"
        return self._stage(ActionKind.ADD_TASK_UPDATE, payload, summary, conversation_id)

    # --- decisions ------------------------------------------------------------------------------

    def confirm(self, action_id: int) -> PendingAction:
        action = self._resolve(action_id, ActionStatus.CONFIRMED)
        try:
            self._executors[action.kind](action)  # the task service commits `action` with it
        except AppError:
            self._db.rollback()  # e.g. the task moved on since the proposal; stays pending
            raise
        return action

    def reject(self, action_id: int) -> PendingAction:
        action = self._resolve(action_id, ActionStatus.REJECTED)
        self._db.commit()
        return action

    # --- helpers --------------------------------------------------------------------------------

    def _stage(
        self, kind: ActionKind, payload: dict, summary: str, conversation_id: int | None
    ) -> PendingAction:
        action = PendingAction(
            user_id=self._actor.id,
            conversation_id=conversation_id,
            kind=kind,
            payload=payload,
            summary=summary[:SUMMARY_MAX_LENGTH],
            status=ActionStatus.PENDING,
        )
        self._db.add(action)
        self._db.flush()
        return action

    def _resolve(self, action_id: int, outcome: ActionStatus) -> PendingAction:
        action = self._actions.find_for_update(action_id)
        if action is None or action.user_id != self._actor.id:
            raise NotFoundError(f"Action {action_id} not found")
        if not action.is_pending:
            raise ConflictError(f"Action {action_id} was already {action.status.value.lower()}")
        action.status = outcome
        action.resolved_at = clock.now()
        audit_service.record(
            self._db,
            actor_id=self._actor.id,
            action=f"pending_action.{outcome.value.lower()}",
            entity_type="pending_action",
            entity_id=action.id,
            details={"kind": action.kind.value, "payload": action.payload},
        )
        return action

    def _apply_status_change(self, action: PendingAction) -> None:
        change = StatusChange(status=action.payload["status"], note=action.payload["note"])
        TaskService(self._db, self._actor).change_status(action.payload["task_id"], change)

    def _apply_work_update(self, action: PendingAction) -> None:
        payload = action.payload
        update = WorkUpdateCreate(content=payload["content"], task_id=payload["task_id"])
        WorkUpdateService(self._db, self._actor).add(payload["project_id"], update)
