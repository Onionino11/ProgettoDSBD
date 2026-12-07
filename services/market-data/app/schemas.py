from datetime import date, datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


class WatchlistAddRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=16, examples=["AAPL"])

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized or len(normalized) > 16:
            raise ValueError("Il simbolo deve avere tra 1 e 16 caratteri validi")
        return normalized


class WatchlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    symbol: str
    created_at: datetime


class LatestPriceResponse(BaseModel):
    symbol: str
    close_price_scaled: int
    close_price: str
    price_date: date
    is_stale: bool


class AveragePriceResponse(BaseModel):
    symbol: str
    days_requested: int
    days_used: int
    average_close_scaled: int
    average_close: str
    latest_price_date: date
    is_stale: bool


class SyncResponse(BaseModel):
    synced: list[str]
    failed: list[str]
