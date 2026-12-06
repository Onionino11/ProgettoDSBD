import uuid
from datetime import datetime

from pydantic import BaseModel


def fmt(scaled: int) -> str:
    """Intero scalato 10^-4 -> stringa decimale esatta, senza float."""
    return f"{scaled // 10000}.{scaled % 10000:04d}"


class CreatePortfolioIn(BaseModel):
    user_id: uuid.UUID


class PositionOut(BaseModel):
    symbol: str
    quantity: int


class PortfolioOut(BaseModel):
    user_id: uuid.UUID
    status: str
    cash_scaled: int
    cash: str
    created_at: datetime
    frozen_at: datetime | None
    positions: list[PositionOut]