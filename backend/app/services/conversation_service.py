"""Assistant conversations: storage (ConversationService) and one chat turn (AssistantService).

Conversations are private: another user's conversation is reported as not found. Only the
user's questions and the assistant's answers are stored; recent ones are replayed to the
model as history on the next turn. A failed turn (e.g. the AI service is down) stores nothing.
"""

from collections import defaultdict
from dataclasses import replace

from sqlalchemy.orm import Session

from app.ai.agent import AgentReply, Assistant
from app.ai.llm import LLMClient
from app.ai.messages import AssistantMessage, ChatMessage, UserMessage
from app.ai.prompts import AssistantProfile, build_assistant_prompt, cited_source_numbers
from app.ai.tools import Toolbox, ToolContext
from app.core import clock
from app.core.errors import NotFoundError
from app.models.conversation import Conversation, ConversationMessage, MessageRole, PendingAction
from app.models.user import User
from app.repositories.conversation_repository import (
    ConversationRepository,
    PendingActionRepository,
)
from app.schemas.chat import ConversationCreate, MessageRead, PendingActionRead
from app.schemas.rag import AnswerSource
from app.services.project_service import ProjectService

HISTORY_LIMIT = 20
DEFAULT_TITLE = "New conversation"
TITLE_PREVIEW_LENGTH = 60


class ConversationService:
    def __init__(self, db: Session, actor: User) -> None:
        self._db = db
        self._actor = actor
        self._conversations = ConversationRepository(db)

    def start(self, data: ConversationCreate) -> Conversation:
        conversation = Conversation(user_id=self._actor.id, title=data.title or DEFAULT_TITLE)
        self._db.add(conversation)
        self._db.commit()
        return conversation

    def list_mine(self) -> list[Conversation]:
        return self._conversations.list_for_user(self._actor.id)

    def get(self, conversation_id: int) -> Conversation:
        conversation = self._conversations.find(conversation_id)
        if conversation is None or conversation.user_id != self._actor.id:
            raise NotFoundError(f"Conversation {conversation_id} not found")
        return conversation

    def messages(self, conversation_id: int) -> list[MessageRead]:
        messages = self._conversations.messages(self.get(conversation_id).id)
        return self._with_actions(messages)

    def history(self, conversation_id: int) -> list[ChatMessage]:
        recent = self._conversations.recent_messages(conversation_id, HISTORY_LIMIT)
        return [_to_chat_message(message) for message in recent]

    def record_turn(
        self, conversation: Conversation, question: str, reply: AgentReply
    ) -> MessageRead:
        answer = ConversationMessage(
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            content=reply.text,
            sources=[source.model_dump(mode="json") for source in _answer_sources(reply)],
        )
        self._db.add(_user_message(conversation.id, question))
        self._db.add(answer)
        self._db.flush()
        PendingActionRepository(self._db).attach_to_message(reply.action_ids, answer.id)
        _touch(conversation, question)
        self._db.commit()
        return self._with_actions([answer])[0]

    def _with_actions(self, messages: list[ConversationMessage]) -> list[MessageRead]:
        actions = self._conversations.actions_for_messages([m.id for m in messages])
        by_message: dict[int, list[PendingAction]] = defaultdict(list)
        for action in actions:
            by_message[action.message_id or 0].append(action)
        return [_to_message_read(message, by_message[message.id]) for message in messages]


class AssistantService:
    """Runs one chat turn: history in, agent with tools, question and answer stored."""

    def __init__(self, context: ToolContext, llm: LLMClient) -> None:
        self._context = context
        self._llm = llm
        self._conversations = ConversationService(context.db, context.user)

    def send(self, conversation_id: int, question: str) -> MessageRead:
        conversation = self._conversations.get(conversation_id)
        history = self._conversations.history(conversation.id)
        toolbox = Toolbox(replace(self._context, conversation_id=conversation.id))
        assistant = Assistant(self._llm, toolbox, self._system_prompt())
        reply = assistant.reply(history, question)
        return self._conversations.record_turn(conversation, question, reply)

    def _system_prompt(self) -> str:
        user = self._context.user
        projects = ProjectService(self._context.db, user).list_visible()
        return build_assistant_prompt(
            AssistantProfile(
                name=user.full_name,
                role=user.role.value,
                today=clock.today().isoformat(),
                projects=[(project.id, project.name) for project in projects],
            )
        )


def _answer_sources(reply: AgentReply) -> list[AnswerSource]:
    cited = cited_source_numbers(reply.text, len(reply.sources))
    return [
        AnswerSource.from_result(number, result, cited=number in cited)
        for number, result in enumerate(reply.sources, start=1)
    ]


def _user_message(conversation_id: int, question: str) -> ConversationMessage:
    return ConversationMessage(
        conversation_id=conversation_id, role=MessageRole.USER, content=question, sources=[]
    )


def _touch(conversation: Conversation, question: str) -> None:
    """Bump the conversation to the top of the list; name it after its first question."""
    conversation.updated_at = clock.now()
    if conversation.title == DEFAULT_TITLE:
        conversation.title = _title_from(question)


def _title_from(question: str) -> str:
    title = " ".join(question.split())
    if len(title) <= TITLE_PREVIEW_LENGTH:
        return title
    return title[: TITLE_PREVIEW_LENGTH - 1].rstrip() + "…"


def _to_chat_message(message: ConversationMessage) -> ChatMessage:
    if message.role == MessageRole.USER:
        return UserMessage(message.content)
    return AssistantMessage(text=message.content)


def _to_message_read(message: ConversationMessage, actions: list[PendingAction]) -> MessageRead:
    return MessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        sources=[AnswerSource.model_validate(source) for source in message.sources],
        actions=[PendingActionRead.model_validate(action) for action in actions],
        created_at=message.created_at,
    )
