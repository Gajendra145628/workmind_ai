from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.conversation import ActionKind, ActionStatus, MessageRole
from app.schemas.common import RequestModel
from app.schemas.rag import AnswerSource

TITLE_MAX_LENGTH = 200
MESSAGE_MAX_LENGTH = 4_000


class ConversationCreate(RequestModel):
    title: str | None = Field(
        default=None,
        max_length=TITLE_MAX_LENGTH,
        description="Optional; defaults to the start of the first question",
    )


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class MessageCreate(RequestModel):
    content: str = Field(min_length=1, max_length=MESSAGE_MAX_LENGTH)


class PendingActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: ActionKind
    summary: str
    payload: dict[str, Any]
    status: ActionStatus
    created_at: datetime
    resolved_at: datetime | None


class MessageRead(BaseModel):
    id: int
    role: MessageRole
    content: str
    sources: list[AnswerSource] = Field(
        default_factory=list, description="Documents the assistant searched for this answer"
    )
    actions: list[PendingActionRead] = Field(
        default_factory=list, description="Changes proposed in this answer, awaiting your OK"
    )
    created_at: datetime
