from collections.abc import Sequence

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, ConversationMessage, PendingAction


class ConversationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find(self, conversation_id: int) -> Conversation | None:
        return self._db.get(Conversation, conversation_id)

    def list_for_user(self, user_id: int) -> list[Conversation]:
        query = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        )
        return list(self._db.scalars(query))

    def messages(self, conversation_id: int) -> list[ConversationMessage]:
        query = (
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.id)
        )
        return list(self._db.scalars(query))

    def recent_messages(self, conversation_id: int, limit: int) -> list[ConversationMessage]:
        """The last `limit` messages, oldest first."""
        query = (
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.id.desc())
            .limit(limit)
        )
        return list(reversed(list(self._db.scalars(query))))

    def actions_for_messages(self, message_ids: Sequence[int]) -> list[PendingAction]:
        query = (
            select(PendingAction)
            .where(PendingAction.message_id.in_(message_ids))
            .order_by(PendingAction.id)
        )
        return list(self._db.scalars(query))


class PendingActionRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find_for_update(self, action_id: int) -> PendingAction | None:
        """Lock the row so two concurrent confirmations can't both run the action."""
        query = select(PendingAction).where(PendingAction.id == action_id).with_for_update()
        return self._db.scalars(query).first()

    def attach_to_message(self, action_ids: Sequence[int], message_id: int) -> None:
        if not action_ids:
            return
        self._db.execute(
            update(PendingAction)
            .where(PendingAction.id.in_(action_ids))
            .values(message_id=message_id)
        )
