from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find(self, user_id: int) -> User | None:
        return self._db.get(User, user_id)

    def find_by_email(self, normalized_email: str) -> User | None:
        return self._db.scalar(select(User).where(User.email == normalized_email))

    def list_all(self) -> list[User]:
        return list(self._db.scalars(select(User).order_by(User.id)))

    def list_active(self) -> list[User]:
        query = select(User).where(User.is_active.is_(True)).order_by(User.full_name, User.id)
        return list(self._db.scalars(query))
