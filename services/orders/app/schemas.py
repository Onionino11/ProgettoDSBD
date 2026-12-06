import uuid
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator


def _format_scaled(value: int | None) -> str | None:
    if value is None:
        return None
    return f"{value // 10000}.{value % 10000:04d}"


class OrderIn(BaseModel):
    user_id: uuid.UUID
    symbol: str = Field(min_length=1, max_length=16)
    side: Literal["BUY", "SELL"]
    quantity: int = Field(gt=0)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned or len(cleaned) > 16:
            raise ValueError("symbol must be between 1 and 16 non-whitespace characters")
        return cleaned


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: uuid.UUID
    idempotency_key: uuid.UUID
    user_id: uuid.UUID
    symbol: str
    side: str
    quantity: int

    price_scaled: int | None = None
    total_amount_scaled: int | None = None
    price_date: date | None = None
    is_stale: bool = False

    status: str
    rejection_reason: str | None = None
    resulting_cash_scaled: int | None = None
    resulting_position_qty: int | None = None

    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def price_usd(self) -> str | None:
        return _format_scaled(self.price_scaled)

    @computed_field
    @property
    def total_amount_usd(self) -> str | None:
        return _format_scaled(self.total_amount_scaled)

    @computed_field
    @property
    def resulting_cash_usd(self) -> str | None:
        return _format_scaled(self.resulting_cash_scaled)