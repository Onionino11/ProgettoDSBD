from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Order


class IdempotencyKeyConflict(Exception):
    pass


def get_order_by_idempotency_key(
    session: Session,
    idempotency_key: UUID,
) -> Order | None:
    stmt = select(Order).where(Order.idempotency_key == idempotency_key)
    return session.scalar(stmt)


def get_order_by_id(session: Session, order_id: UUID) -> Order | None:
    stmt = select(Order).where(Order.order_id == order_id)
    return session.scalar(stmt)


def list_orders_by_user(session: Session, user_id: UUID) -> list[Order]:
    stmt = (
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    )
    return list(session.scalars(stmt).all())


def create_order(
    session: Session,
    *,
    order_id: UUID,
    idempotency_key: UUID,
    payload_hash: str,
    user_id: UUID,
    symbol: str,
    side: str,
    quantity: int,
    price_scaled: int | None,
    total_amount_scaled: int | None,
    price_date: date | None,
    is_stale: bool,
    status: str,
    rejection_reason: str | None = None,
) -> Order:
    order = Order(
        order_id=order_id,
        idempotency_key=idempotency_key,
        payload_hash=payload_hash,
        user_id=user_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        price_scaled=price_scaled,
        total_amount_scaled=total_amount_scaled,
        price_date=price_date,
        is_stale=is_stale,
        status=status,
        rejection_reason=rejection_reason,
    )
    session.add(order)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise IdempotencyKeyConflict(
            f"Idempotency-Key {idempotency_key} already exists"
        ) from exc
    session.refresh(order)
    return order


def finalize_order(
    session: Session,
    order_id: UUID,
    *,
    status: str,
    rejection_reason: str | None,
    resulting_cash_scaled: int | None,
    resulting_position_qty: int | None,
) -> Order:
    order = session.get(Order, order_id)
    if order is None:
        raise ValueError(f"Order {order_id} not found during finalization")

    order.status = status
    order.rejection_reason = rejection_reason
    order.resulting_cash_scaled = resulting_cash_scaled
    order.resulting_position_qty = resulting_position_qty
    order.updated_at = datetime.now(timezone.utc)

    session.commit()
    session.refresh(order)
    return order