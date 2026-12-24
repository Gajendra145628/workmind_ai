from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.standup import Standup


class StandupRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find_for_day(self, user_id: int, standup_date: date) -> Standup | None:
        query = select(Standup).where(
            Standup.user_id == user_id, Standup.standup_date == standup_date
        )
        return self._db.scalar(query)

    def recent(self, user_id: int, limit: int) -> list[Standup]:
        query = (
            select(Standup)
            .where(Standup.user_id == user_id)
            .order_by(Standup.standup_date.desc())
            .limit(limit)
        )
        return list(self._db.scalars(query))
