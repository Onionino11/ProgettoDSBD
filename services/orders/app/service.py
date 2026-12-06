import hashlib
import json
import logging
import uuid
from datetime import date
from uuid import UUID

from sqlalchemy.orm import Session

from app import client, repository
from app.config import SERVICE_NAME
from app.models import Order
from app.observability import log_event
from app.schemas import OrderIn

logger = logging.getLogger(SERVICE_NAME)


class IdempotencyConflictError(Exception):
    pass


class OrderNotFoundError(Exception):
    pass


class OrderRejectedNoPriceError(Exception):
    def __init__(self, order: Order) -> None:
        super().__init__(order.rejection_reason or "Symbol price not found")
        self.order = order


def _compute_payload_hash(order_in: OrderIn) -> str:
    canonical = json.dumps(
        {
            "user_id": str(order_in.user_id),
            "symbol": order_in.symbol,
            "side": order_in.side,
            "quantity": order_in.quantity,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _apply_and_finalize(
    session: Session,
    *,
    order_id: UUID,
    user_id: UUID,
    symbol: str,
    side: str,
    quantity: int,
    price_scaled: int,
    price_date: date,
) -> Order:
    # Chiude sempre la sessione DB prima di una chiamata gRPC remota.
    session.close()

    result = await client.apply_order_in_portfolio(
        order_id=order_id,
        user_id=user_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        unit_price_scaled=price_scaled,
        price_date=price_date,
    )

    finalized = repository.finalize_order(
        session,
        order_id,
        status=result.status,
        rejection_reason=result.reason,
        resulting_cash_scaled=result.resulting_cash_scaled,
        resulting_position_qty=result.resulting_position_qty,
    )
    log_event(
        logger,
        logging.INFO,
        "Ordine finalizzato",
        operation="place_order",
        status=finalized.status,
        extra_fields={"order_id": str(finalized.order_id)},
    )
    return finalized


async def _resolve_existing_order(
    session: Session,
    existing: Order,
    payload_hash: str,
) -> Order:
    if existing.payload_hash != payload_hash:
        raise IdempotencyConflictError(
            "Idempotency-Key already used with a different payload"
        )

    if existing.status in ("EXECUTED", "REJECTED"):
        return existing

    # Stato PENDING: Forward Recovery verso portfolio usando lo stesso order_id.
    if existing.price_scaled is None or existing.price_date is None:
        raise ValueError(f"PENDING order {existing.order_id} is missing price data")

    log_event(
        logger,
        logging.INFO,
        "Avvio forward recovery su ordine PENDING",
        operation="forward_recovery",
        status="PENDING",
        extra_fields={"order_id": str(existing.order_id)},
    )
    order_id = existing.order_id
    user_id = existing.user_id
    symbol = existing.symbol
    side = existing.side
    quantity = existing.quantity
    price_scaled = existing.price_scaled
    price_date = existing.price_date

    return await _apply_and_finalize(
        session,
        order_id=order_id,
        user_id=user_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        price_scaled=price_scaled,
        price_date=price_date,
    )


async def place_order(
    session: Session,
    idempotency_key: UUID,
    order_in: OrderIn,
) -> Order:
    payload_hash = _compute_payload_hash(order_in)

    existing = repository.get_order_by_idempotency_key(session, idempotency_key)
    if existing is not None:
        return await _resolve_existing_order(session, existing, payload_hash)

    # Chiude la sessione DB prima di chiamare market-data via HTTP.
    session.close()

    try:
        latest = await client.get_latest_price(order_in.symbol)
    except client.MarketPriceNotFoundError as exc:
        try:
            rejected = repository.create_order(
                session,
                order_id=uuid.uuid4(),
                idempotency_key=idempotency_key,
                payload_hash=payload_hash,
                user_id=order_in.user_id,
                symbol=order_in.symbol,
                side=order_in.side,
                quantity=order_in.quantity,
                price_scaled=None,
                total_amount_scaled=None,
                price_date=None,
                is_stale=False,
                status="REJECTED",
                rejection_reason=str(exc),
            )
        except repository.IdempotencyKeyConflict:
            winner = repository.get_order_by_idempotency_key(session, idempotency_key)
            if winner is None:
                raise
            return await _resolve_existing_order(session, winner, payload_hash)
        raise OrderRejectedNoPriceError(rejected) from exc

    order_id = uuid.uuid4()
    total_amount_scaled = latest.close_price_scaled * order_in.quantity

    try:
        pending = repository.create_order(
            session,
            order_id=order_id,
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
            user_id=order_in.user_id,
            symbol=order_in.symbol,
            side=order_in.side,
            quantity=order_in.quantity,
            price_scaled=latest.close_price_scaled,
            total_amount_scaled=total_amount_scaled,
            price_date=latest.price_date,
            is_stale=latest.is_stale,
            status="PENDING",
        )
    except repository.IdempotencyKeyConflict:
        winner = repository.get_order_by_idempotency_key(session, idempotency_key)
        if winner is None:
            raise
        return await _resolve_existing_order(session, winner, payload_hash)

    return await _apply_and_finalize(
        session,
        order_id=pending.order_id,
        user_id=pending.user_id,
        symbol=pending.symbol,
        side=pending.side,
        quantity=pending.quantity,
        price_scaled=latest.close_price_scaled,
        price_date=latest.price_date,
    )


def fetch_order(session: Session, order_id: UUID) -> Order:
    order = repository.get_order_by_id(session, order_id)
    if order is None:
        raise OrderNotFoundError(f"Order {order_id} not found")
    return order


def fetch_user_orders(session: Session, user_id: UUID) -> list[Order]:
    return repository.list_orders_by_user(session, user_id)