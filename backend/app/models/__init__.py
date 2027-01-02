"""Import every model here so `Base.metadata` is complete for Alembic and tests."""

from app.models.audit import AuditLog
from app.models.conversation import (
    ActionKind,
    ActionStatus,
    Conversation,
    ConversationMessage,
    MessageRole,
    PendingAction,
)
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.models.meeting import ActionItemStatus, Meeting, MeetingActionItem
from app.models.project import Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.standup import Standup
from app.models.task import Task, TaskPriority, TaskStatus, TaskStatusHistory, WorkUpdate
from app.models.user import Role, User

__all__ = [
    "ActionItemStatus",
    "ActionKind",
    "ActionStatus",
    "AuditLog",
    "Conversation",
    "ConversationMessage",
    "Document",
    "DocumentChunk",
    "DocumentStatus",
    "Meeting",
    "MeetingActionItem",
    "MessageRole",
    "PendingAction",
    "Project",
    "ProjectMember",
    "ProjectRole",
    "ProjectStatus",
    "Role",
    "Standup",
    "Task",
    "TaskPriority",
    "TaskStatus",
    "TaskStatusHistory",
    "User",
    "WorkUpdate",
]
