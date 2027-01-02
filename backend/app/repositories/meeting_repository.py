from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.meeting import Meeting, MeetingActionItem


class MeetingRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find(self, meeting_id: int) -> Meeting | None:
        return self._db.get(Meeting, meeting_id)

    def list_for_project(self, project_id: int) -> list[Meeting]:
        query = (
            select(Meeting)
            .where(Meeting.project_id == project_id)
            .order_by(Meeting.created_at.desc(), Meeting.id.desc())
        )
        return list(self._db.scalars(query))

    def items_for_update(self, meeting_id: int, item_ids: Sequence[int]) -> list[MeetingActionItem]:
        """The meeting's items with these ids, locked so two reviewers can't confirm one twice."""
        query = (
            select(MeetingActionItem)
            .where(MeetingActionItem.meeting_id == meeting_id, MeetingActionItem.id.in_(item_ids))
            .order_by(MeetingActionItem.id)
            .with_for_update()
        )
        return list(self._db.scalars(query))
