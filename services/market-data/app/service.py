from decimal import Decimal, ROUND_HALF_UP
import time
from app.config import RETRY_DELAY_SECONDS
from app.providers import ProviderError
from app.repository import MarketDataRepository


class SymbolNotFoundError(Exception):
    """Sollevata quando nel database non esiste alcun prezzo per il simbolo."""


def format_usd(scaled_value):
    return f"{Decimal(scaled_value) / 10000:.4f}"


class MarketDataService:
    def __init__(self, session, provider):
        self.session = session
        self.repo = MarketDataRepository(session)
        self.provider = provider

    # ------------------------------------------------------------------
    # 1. Gestione Watchlist + Backfill storico a 30 giorni
    # ------------------------------------------------------------------
    def add_to_watchlist(self, user_id, symbol):
        sym = symbol.strip().upper()
        if not sym or len(sym) > 16:
            raise ValueError("Simbolo non valido")

        item = self.repo.add_watchlist_item(user_id, sym)
        needs_backfill = not self.repo.has_prices(sym)
        snapshot = {
            "user_id": item.user_id,
            "symbol": item.symbol,
            "created_at": item.created_at,
        }

        # Chiude sempre la sessione DB prima di chiamare la rete
        self.session.close()

        if needs_backfill:
            self.sync_symbols([sym], days=30)

        return snapshot

    def remove_from_watchlist(self, user_id, symbol):
        sym = symbol.strip().upper()
        if not sym or len(sym) > 16:
            return False
        return self.repo.remove_watchlist_item(user_id, sym)

    def get_user_watchlist(self, user_id):
        return self.repo.list_user_watchlist(user_id)

    # ------------------------------------------------------------------
    # 2. Sincronizzazione Batch (Job giornaliero 22:15 e POST /sync)
    # ------------------------------------------------------------------
    def sync_all_watchlist_symbols(self):
        symbols = self.repo.get_all_distinct_symbols()
        self.session.close()

        if not symbols:
            return {"synced": [], "failed": []}

        return self.sync_symbols(symbols, days=5)

    def sync_symbols(self, symbols, days=5):
        synced = []
        failed = []

        try:
            try:
                data_by_symbol = self.provider.fetch_daily_prices(symbols, days=days)
            except ProviderError:
                time.sleep(RETRY_DELAY_SECONDS)
                data_by_symbol = self.provider.fetch_daily_prices(symbols, days=days)
        except ProviderError as exc:
            err_msg = str(exc)
            for sym in symbols:
                self.repo.mark_sync_failed(sym, err_msg)
                failed.append(sym)
            return {"synced": synced, "failed": failed}

        for sym in symbols:
            rows = data_by_symbol.get(sym, [])
            if not rows:
                self.repo.mark_sync_failed(sym, f"Nessun dato valido restituito per {sym}")
                failed.append(sym)
                continue

            self.repo.upsert_daily_prices(rows)
            self.repo.mark_sync_ok(sym)
            synced.append(sym)

        return {"synced": synced, "failed": failed}

    # ------------------------------------------------------------------
    # 3. Lettura Prezzi (Stale-if-Error e Media Mobile)
    # ------------------------------------------------------------------
    def get_latest_price(self, symbol):
        sym = symbol.strip().upper()
        latest = self.repo.get_latest_price(sym)
        if latest is None:
            raise SymbolNotFoundError(f"Nessun prezzo disponibile per {sym}")

        status = self.repo.get_sync_status(sym)
        is_stale = status is not None and status.last_sync_status == "FAILED"

        return {
            "symbol": sym,
            "close_price_scaled": latest.close_price_scaled,
            "close_price": format_usd(latest.close_price_scaled),
            "price_date": latest.trading_date,
            "is_stale": is_stale,
        }

    def get_average_price(self, symbol, days):
        sym = symbol.strip().upper()
        prices = self.repo.get_recent_prices(sym, days)
        if not prices:
            raise SymbolNotFoundError(f"Nessun prezzo disponibile per {sym}")

        total = sum(p.close_price_scaled for p in prices)
        avg_scaled = int(
            (Decimal(total) / Decimal(len(prices))).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        status = self.repo.get_sync_status(sym)
        is_stale = status is not None and status.last_sync_status == "FAILED"

        return {
            "symbol": sym,
            "days_requested": days,
            "days_used": len(prices),
            "average_close_scaled": avg_scaled,
            "average_close": format_usd(avg_scaled),
            "latest_price_date": prices[0].trading_date,
            "is_stale": is_stale,
        }
