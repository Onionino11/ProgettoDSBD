from datetime import datetime, time as dt_time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import os
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf

from app.config import MARKET_PROVIDER, PROVIDER_TIMEOUT_SECONDS


# ==============================================================================
# 1. COMPONENTI COMUNI (Conversione esatta ed errori)
# ==============================================================================

NY_TZ = ZoneInfo("America/New_York")


class ProviderError(Exception):
    """Errore sollevato quando il provider non riesce a fornire i dati."""


def to_scaled(value) -> int:
    """Trasforma un prezzo decimale in intero scalato 10^-4 USD (es. 185.5 -> 1855000)."""
    d = Decimal(str(value))
    return int((d * 10000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _is_valid_number(value) -> bool:
    if value is None or pd.isna(value):
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _extract_symbol_frame(df: pd.DataFrame, sym: str, total_symbols: int) -> pd.DataFrame | None:
    if isinstance(df.columns, pd.MultiIndex):
        level_0 = df.columns.get_level_values(0)
        if sym in level_0:
            return df[sym]
        if df.columns.nlevels > 1:
            level_1 = df.columns.get_level_values(1)
            if sym in level_1:
                return df.xs(sym, axis=1, level=1)
        return None
    if total_symbols == 1:
        return df
    return None


# ==============================================================================
# 2. MODALITA REALE - Yahoo Finance (Usa internet)
# ==============================================================================

class YFinanceAdapter:
    def fetch_daily_prices(self, symbols, days=5):
        if not symbols:
            return {}

        now_ny = datetime.now(NY_TZ)
        today_ny = now_ny.date()
        market_still_open = now_ny.time() < dt_time(16, 0)

        try:
            df = yf.download(
                tickers=symbols,
                period=f"{days}d",
                interval="1d",
                auto_adjust=False,
                group_by="ticker",
                progress=False,
                threads=False,
                timeout=PROVIDER_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            raise ProviderError(f"Errore Yahoo Finance: {exc}") from exc

        if df is None or df.empty:
            raise ProviderError("Nessun dato ricevuto da Yahoo Finance")

        results = {}
        try:
            for sym in symbols:
                sub = _extract_symbol_frame(df, sym, len(symbols))
                if sub is None or sub.empty or "Close" not in sub.columns:
                    results[sym] = []
                    continue

                sub = sub.dropna(subset=["Close"])
                rows = []

                for idx, row in sub.iterrows():
                    trading_day = idx.date() if hasattr(idx, "date") else idx
                    if trading_day > today_ny or (trading_day == today_ny and market_still_open):
                        continue

                    close_raw = row["Close"]
                    if not _is_valid_number(close_raw):
                        continue
                    close_scaled = to_scaled(close_raw)
                    if close_scaled <= 0:
                        continue

                    open_raw = row.get("Open") if hasattr(row, "get") else row["Open"]
                    high_raw = row.get("High") if hasattr(row, "get") else row["High"]
                    low_raw = row.get("Low") if hasattr(row, "get") else row["Low"]
                    vol_raw = row.get("Volume") if hasattr(row, "get") else row["Volume"]

                    open_scaled = to_scaled(open_raw) if _is_valid_number(open_raw) else close_scaled
                    high_scaled = to_scaled(high_raw) if _is_valid_number(high_raw) else close_scaled
                    low_scaled = to_scaled(low_raw) if _is_valid_number(low_raw) else close_scaled

                    if open_scaled < 0 or high_scaled < 0 or low_scaled < 0:
                        continue

                    volume = max(0, int(float(vol_raw))) if _is_valid_number(vol_raw) else 0

                    rows.append({
                        "symbol": sym,
                        "trading_date": trading_day,
                        "open_price_scaled": open_scaled,
                        "high_price_scaled": high_scaled,
                        "low_price_scaled": low_scaled,
                        "close_price_scaled": close_scaled,
                        "volume": volume,
                    })

                results[sym] = rows
        except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
            raise ProviderError(f"Errore parsing dati Yahoo Finance: {exc}") from exc

        return results


# ==============================================================================
# 3. MODALITA OFFLINE SIMULATA - Mock (Senza internet, per test ed esame)
# ==============================================================================

class MockMarketDataAdapter:
    BASE_PRICES = {
        "AAPL": 185,
        "MSFT": 420,
        "GOOGL": 175,
    }

    def fetch_daily_prices(self, symbols, days=5):
        day = datetime.now(NY_TZ).date() - timedelta(days=1)
        results = {}

        for sym in symbols:
            base = Decimal(self.BASE_PRICES.get(sym, 100))
            rows = []
            cursor = day

            while len(rows) < days:
                if cursor.weekday() < 5:
                    price = max(Decimal("1.0000"), base - Decimal(len(rows)))
                    open_low = max(Decimal("0.0000"), price - 1)
                    rows.append({
                        "symbol": sym,
                        "trading_date": cursor,
                        "open_price_scaled": to_scaled(open_low),
                        "high_price_scaled": to_scaled(price + 1),
                        "low_price_scaled": to_scaled(open_low),
                        "close_price_scaled": to_scaled(price),
                        "volume": 10_000_000,
                    })
                cursor -= timedelta(days=1)

            rows.reverse()
            results[sym] = rows

        return results


# ==============================================================================
# 4. SELETTORE PROVIDER (Sceglie quale delle due modalita attivare)
# ==============================================================================

def get_market_provider():
    mode = os.getenv("MARKET_PROVIDER", MARKET_PROVIDER).strip().lower()
    if mode == "mock":
        return MockMarketDataAdapter()
    return YFinanceAdapter()
