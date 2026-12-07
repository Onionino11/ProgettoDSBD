import uuid
from datetime import datetime

from pydantic import BaseModel #schemi Pydantic descrivono i dati che entrano ed escono dalle API.


def fmt(scaled: int) -> str: #converte l'importo scalato in una stringa decimale esatta.
    """Intero scalato 10^-4 -> stringa decimale esatta, senza float."""
    return f"{scaled // 10000}.{scaled % 10000:04d}"


class CreatePortfolioIn(BaseModel):
    user_id: uuid.UUID #per creare portafoglio srrve user_id valido


class PositionOut(BaseModel):
    symbol: str
    quantity: int  #posizione restituita al client


class PortfolioOut(BaseModel): #risposta completa del portafoglio.
    user_id: uuid.UUID
    status: str
    cash_scaled: int
    cash: str
    created_at: datetime
    frozen_at: datetime | None
    positions: list[PositionOut]