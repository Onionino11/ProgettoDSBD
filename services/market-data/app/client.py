from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status

from app.database import SessionLocal
from app.providers import get_market_provider
from app.schemas import (
    AveragePriceResponse,
    LatestPriceResponse,
    SyncResponse,
    WatchlistAddRequest,
    WatchlistItemResponse,
)
from app.service import MarketDataService, SymbolNotFoundError

CET_TZ = ZoneInfo("Europe/Rome")


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_service(session=Depends(get_session)):
    provider = get_market_provider()
    return MarketDataService(session, provider)


def run_daily_sync_job():
    """Job schedulato ogni giorno alle 22:15 CET."""
    session = SessionLocal()
    try:
        service = MarketDataService(session, get_market_provider())
        service.sync_all_watchlist_symbols()
    finally:
        session.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = BackgroundScheduler(timezone=CET_TZ)
    scheduler.add_job(
        run_daily_sync_job,
        trigger="cron",
        hour=22,
        minute=15,
        id="daily_market_sync",
        replace_existing=True,
    )
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="Market Data Service", lifespan=lifespan)


# ==============================================================================
# 1. Healthcheck
# ==============================================================================

@app.get("/health")
def health():
    return {"status": "ok"}


# ==============================================================================
# 2. Gestione Watchlist
# ==============================================================================

@app.post(
    "/watchlist",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist_item(
    payload: WatchlistAddRequest,
    x_user_id: str = Header(..., alias="X-User-Id"),
    service: MarketDataService = Depends(get_service),
):
    return service.add_to_watchlist(x_user_id, payload.symbol)


@app.get("/watchlist", response_model=list[WatchlistItemResponse])
def list_watchlist(
    x_user_id: str = Header(..., alias="X-User-Id"),
    service: MarketDataService = Depends(get_service),
):
    return service.get_user_watchlist(x_user_id)


@app.delete("/watchlist/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist_item(
    symbol: str,
    x_user_id: str = Header(..., alias="X-User-Id"),
    service: MarketDataService = Depends(get_service),
):
    removed = service.remove_from_watchlist(x_user_id, symbol)
    if not removed:
        raise HTTPException(status_code=404, detail="Simbolo non trovato in watchlist")


# ==============================================================================
# 3. Lettura Prezzi e Media Mobile
# ==============================================================================

@app.get("/prices/{symbol}", response_model=LatestPriceResponse)
def get_latest_price(
    symbol: str,
    service: MarketDataService = Depends(get_service),
):
    try:
        return service.get_latest_price(symbol)
    except SymbolNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/prices/{symbol}/average", response_model=AveragePriceResponse)
def get_average_price(
    symbol: str,
    days: int = Query(default=5, ge=1, le=30),
    service: MarketDataService = Depends(get_service),
):
    try:
        return service.get_average_price(symbol, days)
    except SymbolNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ==============================================================================
# 4. Sincronizzazione Manuale / Batch
# ==============================================================================

@app.post("/sync", response_model=SyncResponse)
def trigger_manual_sync(service: MarketDataService = Depends(get_service)):
    return service.sync_all_watchlist_symbols()