from fastapi import APIRouter, status

from app.ai.tools import ToolContext
from app.api.deps import CurrentUser, DbSession, KnowledgeBaseDep, LLMDep
from app.models.conversation import Conversation
from app.schemas.chat import ConversationCreate, ConversationRead, MessageCreate, MessageRead
from app.services.conversation_service import AssistantService, ConversationService

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/conversations", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
def start_conversation(data: ConversationCreate, user: CurrentUser, db: DbSession) -> Conversation:
    return ConversationService(db, user).start(data)


@router.get("/conversations", response_model=list[ConversationRead])
def list_conversations(user: CurrentUser, db: DbSession) -> list[Conversation]:
    """Your conversations, most recently active first."""
    return ConversationService(db, user).list_mine()


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageRead])
def list_messages(conversation_id: int, user: CurrentUser, db: DbSession) -> list[MessageRead]:
    return ConversationService(db, user).messages(conversation_id)


@router.post("/conversations/{conversation_id}/messages", response_model=MessageRead)
def send_message(
    conversation_id: int,
    message: MessageCreate,
    user: CurrentUser,
    db: DbSession,
    kb: KnowledgeBaseDep,
    llm: LLMDep,
) -> MessageRead:
    """Ask the assistant. It can read your tasks, project metrics and documents.

    Changes it suggests come back as `actions` with status PENDING; nothing is changed until
    you confirm them with `POST /actions/{id}/confirm`. Returns 503 (`llm_unavailable`) if the
    AI service is down or not configured; the question is then not stored.
    """
    service = AssistantService(ToolContext(db=db, user=user, kb=kb, llm=llm))
    return service.send(conversation_id, message.content)
