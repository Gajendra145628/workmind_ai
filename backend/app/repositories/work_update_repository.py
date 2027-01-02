from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.task import WorkUpdate
from app.repositories.task_repository import DEFAULT_PAGE_SIZE


@dataclass(frozen=True)
class WorkUpdateFilter:
    project_ids: list[int] | None = None
    user_id: int | None = None
    task_id: int | None = None
    since: datetime | None = None
    limit: int = DEFAULT_PAGE_SIZE


class WorkUpdateRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def search(self, criteria: WorkUpdateFilter) -> list[WorkUpdate]:
        query = select(WorkUpdate)
        if criteria.project_ids is not None:
            query = query.where(WorkUpdate.project_id.in_(criteria.project_ids))
        if criteria.user_id is not None:
            query = query.where(WorkUpdate.user_id == criteria.user_id)
        if criteria.task_id is not None:
            query = query.where(WorkUpdate.task_id == criteria.task_id)
        if criteria.since is not None:
            query = query.where(WorkUpdate.created_at >= criteria.since)
        query = query.order_by(WorkUpdate.created_at.desc(), WorkUpdate.id.desc())
        return list(self._db.scalars(query.limit(criteria.limit)))
