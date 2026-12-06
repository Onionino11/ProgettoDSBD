import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError

from . import client, repository as repo
from .db import SessionLocal
from .models import AppliedOrder, Portfolio, Position
from .schemas import fmt


class UserNotFound(Exception): ...
class PortfolioExists(Exception): ...
class PortfolioNotFound(Exception): ...


@dataclass(frozen=True)
class Outcome:
    status: str               # EXECUTED | REJECTED
    reason: str
    cash_scaled: int
    position_qty: int


# ---------- REST ----------
def _view(s, pf: Portfolio) -> dict:
    return {
        "user_id": pf.user_id, "status": pf.status,
        "cash_scaled": pf.cash_scaled, "cash": fmt(pf.cash_scaled),
        "created_at": pf.created_at, "frozen_at": pf.frozen_at,
        "positions": [{"symbol": p.symbol, "quantity": p.quantity}
                      for p in repo.list_positions(s, pf.user_id)],
    }


def create_portfolio(user_id: uuid.UUID) -> dict:
    if not client.user_exists(user_id):        # chiamata remota, nessuna sessione aperta
        raise UserNotFound()
    try:
        with SessionLocal.begin() as s:
            pf = Portfolio(user_id=user_id)    # cash = 100000000 dal default del DB
            s.add(pf)
            s.flush()
            s.refresh(pf)
            return _view(s, pf)
    except IntegrityError:                     # PK già presente
        raise PortfolioExists()


def get_portfolio(user_id: uuid.UUID) -> dict:
    with SessionLocal() as s:
        pf = s.get(Portfolio, user_id)
        if pf is None:
            raise PortfolioNotFound()
        return _view(s, pf)


def freeze_portfolio(user_id: uuid.UUID) -> dict:
    with SessionLocal.begin() as s:
        if not repo.freeze_portfolio(s, user_id):
            raise PortfolioNotFound()
        return _view(s, s.get(Portfolio, user_id))


# ---------- gRPC ApplyOrder ----------
def _outcome(rec: AppliedOrder) -> Outcome:
    return Outcome(rec.status, rec.reason, rec.resulting_cash_scaled, rec.resulting_position_qty)


def apply_order(order_id: uuid.UUID, user_id: uuid.UUID, symbol: str,
                side: str, quantity: int, unit_price_scaled: int) -> Outcome:
    try:
        with SessionLocal.begin() as s:        # una sola transazione ACID
            return _apply(s, order_id, user_id, symbol, side, quantity, unit_price_scaled)
    except IntegrityError:
        # Due richieste con lo stesso order_id: la seconda ha perso sulla PK.
        with SessionLocal() as s:
            saved = repo.get_applied(s, order_id)
            if saved:
                return _outcome(saved)
        raise


def _apply(s, order_id, user_id, symbol, side, quantity, price) -> Outcome:
    if (saved := repo.get_applied(s, order_id)):          # 1. già applicato? (Invariante 2)
        return _outcome(saved)

    pf = repo.lock_portfolio(s, user_id)                  # 2. FOR UPDATE su portfolios

    if (saved := repo.get_applied(s, order_id)):          # ri-controllo dopo il lock
        return _outcome(saved)

    pos = repo.lock_position(s, user_id, symbol) if pf else None   # poi positions
    qty = pos.quantity if pos else 0
    total = quantity * price

    reason = ""                                           # 3. verifiche
    if pf is None:
        reason = "PORTFOLIO_NOT_FOUND"
    elif pf.status != "ACTIVE":
        reason = "PORTFOLIO_FROZEN"
    elif side == "BUY" and pf.cash_scaled < total:
        reason = "INSUFFICIENT_CASH"
    elif side == "SELL" and qty < quantity:
        reason = "INSUFFICIENT_SHARES"

    if not reason:                                        # 4. applica
        if side == "BUY":
            pf.cash_scaled -= total
            qty += quantity
        else:
            pf.cash_scaled += total
            qty -= quantity
        if pos is None:
            s.add(Position(user_id=user_id, symbol=symbol, quantity=qty))
        else:
            pos.quantity = qty
        s.flush()

    rec = AppliedOrder(
        order_id=order_id, user_id=user_id, symbol=symbol, side=side,
        quantity=quantity, unit_price_scaled=price, total_amount_scaled=total,
        status="REJECTED" if reason else "EXECUTED", reason=reason,
        resulting_cash_scaled=pf.cash_scaled if pf else 0,
        resulting_position_qty=qty,
    )
    s.add(rec)
    s.flush()                                             # qui scatta l'eventuale IntegrityError
    return _outcome(rec)                                  # il COMMIT avviene all'uscita del with