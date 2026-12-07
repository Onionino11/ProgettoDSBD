from contextlib import asynccontextmanager
import logging
import time
import uuid
from zoneinfo import ZoneInfo
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import LOG_LEVEL, SERVICE_NAME
from app.db import SessionLocal, get_session
from app.observability import (
    RequestIdLoggingMiddleware,
    configure_logging,
    log_event,
    reset_request_id,
    set_request_id,
)
from app.providers import get_market_provider
from app.repository import DuplicateWatchlistItem
from app.schemas import (
    AveragePriceResponse,
    LatestPriceResponse,
    SyncResponse,
    WatchlistAddRequest,
    WatchlistItemResponse,
)
from app.service import MarketDataService, SymbolNotFoundError

CET_TZ = ZoneInfo("Europe/Rome")
logger = configure_logging(SERVICE_NAME, LOG_LEVEL)


def get_service(session: Session = Depends(get_session)) -> MarketDataService:
    provider = get_market_provider()
    return MarketDataService(session, provider)


def run_daily_sync_job() -> None:
    """Job schedulato ogni giorno alle 22:15 Europe/Rome."""
    token = set_request_id(f"cron-{uuid.uuid4()}")
    start = time.monotonic()
    session = SessionLocal()
    try:
        service = MarketDataService(session, get_market_provider())
        result = service.sync_all_watchlist_symbols()
        duration_ms = (time.monotonic() - start) * 1000.0
        log_event(
            logger,
            logging.INFO,
            "Job giornaliero completato",
            operation="cron.daily_market_sync",
            status="OK",
            duration_ms=duration_ms,
            extra_fields={
                "synced_count": len(result.get("synced", [])),
                "failed_count": len(result.get("failed", [])),
            },
        )
    except Exception:
        duration_ms = (time.monotonic() - start) * 1000.0
        log_event(
            logger,
            logging.ERROR,
            "Errore nel job giornaliero di sincronizzazione",
            operation="cron.daily_market_sync",
            status="ERROR",
            duration_ms=duration_ms,
            exc_info=True,
        )
    finally:
        session.close()
        reset_request_id(token)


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
    log_event(
        logger,
        logging.INFO,
        "Scheduler avviato",
        operation="lifespan.startup",
        status="OK",
    )
    try:
        yield
    finally:
        scheduler.shutdown()
        log_event(
            logger,
            logging.INFO,
            "Scheduler arrestato",
            operation="lifespan.shutdown",
            status="OK",
        )


app = FastAPI(title="market-data", lifespan=lifespan)
app.add_middleware(RequestIdLoggingMiddleware, logger=logger)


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
    "/watchlists/{user_id}",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist_item(
    user_id: uuid.UUID,
    payload: WatchlistAddRequest,
    service: MarketDataService = Depends(get_service),
):
    try:
        return service.add_to_watchlist(user_id, payload.symbol)
    except DuplicateWatchlistItem as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Simbolo gia presente in watchlist",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@app.get("/watchlists/{user_id}", response_model=list[WatchlistItemResponse])
def list_watchlist(
    user_id: uuid.UUID,
    service: MarketDataService = Depends(get_service),
):
    return service.get_user_watchlist(user_id)


@app.delete("/watchlists/{user_id}/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist_item(
    user_id: uuid.UUID,
    symbol: str,
    service: MarketDataService = Depends(get_service),
):
    removed = service.remove_from_watchlist(user_id, symbol)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Simbolo non trovato in watchlist",
        )


# ==============================================================================
# 3. Lettura Prezzi e Media Mobile
# ==============================================================================

@app.get("/prices/{symbol}/latest", response_model=LatestPriceResponse)
def get_latest_price(
    symbol: str,
    service: MarketDataService = Depends(get_service),
):
    try:
        return service.get_latest_price(symbol)
    except SymbolNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get("/prices/{symbol}/average", response_model=AveragePriceResponse)
def get_average_price(
    symbol: str,
    days: int = Query(default=5, ge=1, le=365),
    service: MarketDataService = Depends(get_service),
):
    try:
        return service.get_average_price(symbol, days)
    except SymbolNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# ==============================================================================
# 4. Sincronizzazione Manuale / Batch
# ==============================================================================

@app.post("/sync", response_model=SyncResponse)
def trigger_manual_sync(service: MarketDataService = Depends(get_service)):
    return service.sync_all_watchlist_symbols()
