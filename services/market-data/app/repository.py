from sqlalchemy import delete, distinct, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from app.models import DailyPrice, SymbolSyncStatus, WatchlistItem, utc_now


class DuplicateWatchlistItem(Exception):
    """Sollevata quando la coppia (user_id, symbol) esiste già."""


class MarketDataRepository:
    def __init__(self, session):
        self.session = session

    # ------------------------------------------------------------------
    # 1. Watchlist
    # ------------------------------------------------------------------
    def add_watchlist_item(self, user_id, symbol):
        item = WatchlistItem(user_id=user_id, symbol=symbol)
        self.session.add(item)
        try:
            self.session.commit()
            self.session.refresh(item)
            return item
        except IntegrityError as exc:
            self.session.rollback()
            raise DuplicateWatchlistItem() from exc

    def remove_watchlist_item(self, user_id, symbol):
        stmt = delete(WatchlistItem).where(
            WatchlistItem.user_id == user_id,
            WatchlistItem.symbol == symbol,
        )
        result = self.session.execute(stmt)
        self.session.commit()
        return (result.rowcount or 0) > 0

    def list_user_watchlist(self, user_id):
        stmt = (
            select(WatchlistItem)
            .where(WatchlistItem.user_id == user_id)
            .order_by(WatchlistItem.symbol.asc())
        )
        return list(self.session.scalars(stmt).all())

    def get_all_distinct_symbols(self):
        stmt = select(distinct(WatchlistItem.symbol)).order_by(WatchlistItem.symbol.asc())
        return list(self.session.scalars(stmt).all())

    # ------------------------------------------------------------------
    # 2. Daily Prices (OHLCV)
    # ------------------------------------------------------------------
    def has_prices(self, symbol):
        stmt = select(DailyPrice.id).where(DailyPrice.symbol == symbol).limit(1)
        return self.session.scalar(stmt) is not None

    def upsert_daily_prices(self, rows):
        if not rows:
            return 0

        now = utc_now()
        payload = [{**row, "fetched_at": now} for row in rows]

        stmt = pg_insert(DailyPrice).values(payload)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_daily_prices_symbol_date",
            set_={
                "open_price_scaled": stmt.excluded.open_price_scaled,
                "high_price_scaled": stmt.excluded.high_price_scaled,
                "low_price_scaled": stmt.excluded.low_price_scaled,
                "close_price_scaled": stmt.excluded.close_price_scaled,
                "volume": stmt.excluded.volume,
                "fetched_at": stmt.excluded.fetched_at,
            },
        )
        self.session.execute(stmt)
        self.session.commit()
        return len(payload)

    def get_latest_price(self, symbol):
        stmt = (
            select(DailyPrice)
            .where(DailyPrice.symbol == symbol)
            .order_by(DailyPrice.trading_date.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def get_recent_prices(self, symbol, days):
        stmt = (
            select(DailyPrice)
            .where(DailyPrice.symbol == symbol)
            .order_by(DailyPrice.trading_date.desc())
            .limit(days)
        )
        return list(self.session.scalars(stmt).all())

    # ------------------------------------------------------------------
    # 3. Sync Status (Stale-if-Error)
    # ------------------------------------------------------------------

    def mark_sync_ok(self, symbol):
        now = utc_now()
        stmt = pg_insert(SymbolSyncStatus).values(
            symbol=symbol,
            last_sync_status="OK",
            last_sync_attempt_at=now,
            last_successful_sync_at=now,
            last_error=None,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[SymbolSyncStatus.symbol],
            set_={
                "last_sync_status": "OK",
                "last_sync_attempt_at": now,
                "last_successful_sync_at": now,
                "last_error": None,
                "updated_at": now,
            },
        )
        self.session.execute(stmt)
        self.session.commit()

    def mark_sync_failed(self, symbol, error_msg):
        now = utc_now()
        stmt = pg_insert(SymbolSyncStatus).values(
            symbol=symbol,
            last_sync_status="FAILED",
            last_sync_attempt_at=now,
            last_successful_sync_at=None,
            last_error=error_msg,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[SymbolSyncStatus.symbol],
            set_={
                "last_sync_status": "FAILED",
                "last_sync_attempt_at": now,
                "last_error": error_msg,
                "updated_at": now,
            },
        )
        self.session.execute(stmt)
        self.session.commit()

    def get_sync_status(self, symbol):
        return self.session.get(SymbolSyncStatus, symbol)