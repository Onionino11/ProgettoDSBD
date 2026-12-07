from datetime import date, datetime
from pydantic import BaseModel, Field


class WatchlistAddRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=16, examples=["AAPL"])


class WatchlistItemResponse(BaseModel):
    user_id: str
    symbol: str
    added_at: datetime

    class Config:
        from_attributes = True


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