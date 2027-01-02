from datetime import date

from sqlalchemy import Date, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Standup(TimestampMixin, Base):
    """A user's confirmed daily stand-up. One per user per day; saving again replaces it."""

    __tablename__ = "standups"
    __table_args__ = (UniqueConstraint("user_id", "standup_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    standup_date: Mapped[date] = mapped_column(Date)
    content: Mapped[str] = mapped_column(Text)
