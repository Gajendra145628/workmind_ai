"""Import every model here so `Base.metadata` is complete for Alembic and tests."""

from app.models.audit import AuditLog
from app.models.user import Role, User

__all__ = ["AuditLog", "Role", "User"]
