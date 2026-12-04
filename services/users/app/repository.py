from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import RETENTION_MONTHS
from app.models import User


class EmailAlreadyInUse(Exception):
    pass


def create_user(session: Session, email: str) -> User:
    user = User(email=email)
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise EmailAlreadyInUse(f"Email {email} is already active")
    session.refresh(user)
    return user


def get_active_user_by_id(session: Session, user_id: UUID) -> User | None:
    stmt = select(User).where(
        User.user_id == user_id,
        User.status == "ACTIVE",
    )
    return session.scalar(stmt)


def mark_user_deleted(session: Session, user: User) -> User:
    now = datetime.now(timezone.utc)
    user.status = "DELETED"
    user.deleted_at = now
    user.retention_expires_at = now + relativedelta(months=RETENTION_MONTHS)
    session.commit()
    session.refresh(user)
    return user