import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .models import AppliedOrder, Portfolio, Position

#si occupa di eseguire le operazioni richieste.

#Cerca nella tabella applied_orders un ordine con quello specifico identificativo. Se lo trova, restituisce il record.
#serve per l'idempotenza
def get_applied(s: Session, order_id: uuid.UUID) -> AppliedOrder | None:
    return s.get(AppliedOrder, order_id)

#Costruisce una query SQLAlchemy che recupera il portafoglio e applica FOR UPDATE
#È il meccanismo che utilizzi per gestire gli ordini concorrenti.
def lock_portfolio(s: Session, user_id: uuid.UUID) -> Portfolio | None:
    stmt = select(Portfolio).where(Portfolio.user_id == user_id).with_for_update()
    return s.execute(stmt).scalar_one_or_none()

#se stai acquistando Apple, recupera e blocca la posizione AAPL.
def lock_position(s: Session, user_id: uuid.UUID, symbol: str) -> Position | None:
    stmt = (select(Position)
            .where(Position.user_id == user_id, Position.symbol == symbol)
            .with_for_update())
    return s.execute(stmt).scalar_one_or_none()

#utilizzata quando devi restituire il portafoglio completo attraverso l'endpoint GET.
def list_positions(s: Session, user_id: uuid.UUID) -> list[Position]:
    stmt = select(Position).where(Position.user_id == user_id).order_by(Position.symbol)
    return list(s.execute(stmt).scalars())

#aggiorna direttamente la riga del portafoglio.
def freeze_portfolio(s: Session, user_id: uuid.UUID) -> bool:
    """UPDATE idempotente: frozen_at resta quello della prima volta."""
    stmt = (update(Portfolio)
            .where(Portfolio.user_id == user_id)
            .values(status="FROZEN",
                    frozen_at=func.coalesce(Portfolio.frozen_at, func.now()),
                    updated_at=func.now())
            .returning(Portfolio.user_id))
    return s.execute(stmt).first() is not None
#see frozen_at è ancora NULL, viene impostato con l'ora corrente. Se è già valorizzato, viene mantenuto il valore precedente.