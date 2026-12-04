import uuid
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import client, repository
from app.config import RETENTION_MONTHS
from app.models import User


class EmailAlreadyExistsError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


class UserAlreadyDeletedError(Exception):
    pass


def register_user(session: Session, email: str) -> User:
    try:
        return repository.create_user(session, email=email.lower().strip())
    except IntegrityError as exc:
        session.rollback()
        raise EmailAlreadyExistsError(f"Email già registrata: {email}") from exc


def fetch_user(session: Session, user_id: uuid.UUID) -> User:
    user = repository.get_user_by_id(session, user_id)
    if user is None:
        raise UserNotFoundError(f"Utente {user_id} non trovato")
    return user


async def delete_user(session: Session, user_id: uuid.UUID) -> User:
    user = fetch_user(session, user_id)
    if user.status == "DELETED":
        raise UserAlreadyDeletedError(f"Utente {user_id} già cancellato")

    # 1. Congela prima il portafoglio sul microservizio esterno
    await client.freeze_portfolio(user_id)

    # 2. Applica il Soft Delete e imposta la scadenza di retention a 12 mesi
    now = datetime.now(timezone.utc)
    retention_expires = now + relativedelta(months=RETENTION_MONTHS)

    return repository.soft_delete_user(
        session=session,
        user=user,
        deleted_at=now,
        retention_expires_at=retention_expires,
    )