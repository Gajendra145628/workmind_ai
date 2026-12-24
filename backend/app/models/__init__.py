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
from app.models.project import Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.task import Task, TaskPriority, TaskStatus, TaskStatusHistory, WorkUpdate
from app.models.user import Role, User

__all__ = [
    "ActionKind",
    "ActionStatus",
    "AuditLog",
    "Conversation",
    "ConversationMessage",
    "Document",
    "DocumentChunk",
    "DocumentStatus",
    "MessageRole",
    "PendingAction",
    "Project",
    "ProjectMember",
    "ProjectRole",
    "ProjectStatus",
    "Role",
    "Task",
    "TaskPriority",
    "TaskStatus",
    "TaskStatusHistory",
    "User",
    "WorkUpdate",
]
