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


#  REST 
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
# apro users (non mantengo una sessione DB durante una chiamata remota), apro sessione e transazione, creo oggetto pyhon che rappresenta portafogliio, inserimento oggetto in sessione, recupero valori presenti in db e mostro portafogli a schermo


def get_portfolio(user_id: uuid.UUID) -> dict:
    with SessionLocal() as s:
        pf = s.get(Portfolio, user_id)
        if pf is None:
            raise PortfolioNotFound()
        return _view(s, pf)
#Apre una sessione, cerca il portafoglio tramite la sua chiave primaria e, se esiste, restituisce i suoi dati.


def freeze_portfolio(user_id: uuid.UUID) -> dict:
    with SessionLocal.begin() as s:
        if not repo.freeze_portfolio(s, user_id):
            raise PortfolioNotFound()
        return _view(s, s.get(Portfolio, user_id))


# gRPC ApplyOrder
def _outcome(rec: AppliedOrder) -> Outcome:
    return Outcome(rec.status, rec.reason, rec.resulting_cash_scaled, rec.resulting_position_qty)

#La funzione apply_order() riceve una richiesta di acquisto o vendita da orders e deve aggiornare il portafoglio.
#sotto msg gRPC 
def apply_order(order_id: uuid.UUID, user_id: uuid.UUID, symbol: str,
                side: str, quantity: int, unit_price_scaled: int) -> Outcome:
    try:
        with SessionLocal.begin() as s:        # una sola transazione ACID
            return _apply(s, order_id, user_id, symbol, side, quantity, unit_price_scaled)
    except IntegrityError:
        # Due richieste con lo stesso order_id: la seconda ha perso sulla PK.
        with SessionLocal() as s:
            #Questo significa che le modifiche a portfolios, positions e applied_orders vengono confermate insieme
            saved = repo.get_applied(s, order_id)
            if saved:
                return _outcome(saved)
        raise


def _apply(s, order_id, user_id, symbol, side, quantity, price) -> Outcome:
    #controllo idempotenza
    if (saved := repo.get_applied(s, order_id)):  #:= permette di assegnare un valore e utilizzarlo contemporaneamente nella condizione.
        return _outcome(saved)
    #Recuperi il portafoglio attraverso SELECT FOR UPDATE.
    pf = repo.lock_portfolio(s, user_id)                  
    # se n'altra transazione che vuole modificare lo stesso portafoglio deve attendere.
    #secondo controllo: se trova l'ordine già registrato e restituisce il risultato salvato.
    if (saved := repo.get_applied(s, order_id)):          
        return _outcome(saved)

    pos = repo.lock_position(s, user_id, symbol) if pf else None   # poi positions
    qty = pos.quantity if pos else 0
    #si Calcoli anche l'importo complessivo dell'operazione:
    total = quantity * price
 #verifica condizioni 
    reason = ""                                           
    if pf is None:
        reason = "PORTFOLIO_NOT_FOUND"
    elif pf.status != "ACTIVE":
        reason = "PORTFOLIO_FROZEN"
    elif side == "BUY" and pf.cash_scaled < total:
        reason = "INSUFFICIENT_CASH"
    elif side == "SELL" and qty < quantity:
        reason = "INSUFFICIENT_SHARES"
 #modifica dei dati: per un acquisto: sottraggo costo e incremento quantitià di azioni 
 #per vendita: aggiungo ricavato al cash e diminuisco quantià di azioni
    if not reason:                                       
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
    s.flush()   
    return _outcome(rec)                                       
#nb l'aggiornamento del cash, la modifica della posizione e la registrazione dell'ordine vengono confermati nella stessa transazione.          