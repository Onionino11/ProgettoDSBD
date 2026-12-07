from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import os
from zoneinfo import ZoneInfo
import yfinance as yf


# ==============================================================================
# 1. COMPONENTI COMUNI (Conversione esatta ed errori)
# ==============================================================================

NY_TZ = ZoneInfo("America/New_York")


class ProviderError(Exception):
    """Errore sollevato quando il provider non riesce a fornire i dati."""


def to_scaled(value):
    """Trasforma un prezzo decimale in intero scalato 10^-4 USD (es. 185.5 -> 1855000)."""
    d = Decimal(str(value))
    return int((d * 10000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# ==============================================================================
# 2. MODALITÀ REALE — Yahoo Finance (Usa internet)
# ==============================================================================

class YFinanceAdapter:
    def fetch_daily_prices(self, symbols, days=5):
        if not symbols:
            return {}

        today_ny = datetime.now(NY_TZ).date()

        try:
            df = yf.download(
                tickers=symbols,
                period=f"{days}d",
                interval="1d",
                auto_adjust=False,
                group_by="ticker",
                progress=False,
                threads=False,
            )
        except Exception as exc:
            raise ProviderError(f"Errore Yahoo Finance: {exc}") from exc

        if df is None or df.empty:
            raise ProviderError("Nessun dato ricevuto da Yahoo Finance")

        results = {}
        for sym in symbols:
            if sym not in df.columns.get_level_values(0):
                results[sym] = []
                continue

            sub = df[sym].dropna(subset=["Close"])
            rows = []

            for idx, row in sub.iterrows():
                trading_day = idx.date()

                if trading_day >= today_ny:
                    continue

                rows.append({
                    "symbol": sym,
                    "trading_date": trading_day,
                    "open_price_scaled": to_scaled(row["Open"]),
                    "high_price_scaled": to_scaled(row["High"]),
                    "low_price_scaled": to_scaled(row["Low"]),
                    "close_price_scaled": to_scaled(row["Close"]),
                    "volume": int(row["Volume"] or 0),
                })

            results[sym] = rows

        return results


# ==============================================================================
# 3. MODALITÀ OFFLINE SIMULATA — Mock (Senza internet, per test ed esame)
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
                if cursor.weekday() < 5:  # Salta sabato e domenica
                    price = base - Decimal(len(rows))
                    rows.append({
                        "symbol": sym,
                        "trading_date": cursor,
                        "open_price_scaled": to_scaled(price - 1),
                        "high_price_scaled": to_scaled(price + 1),
                        "low_price_scaled": to_scaled(price - 1),
                        "close_price_scaled": to_scaled(price),
                        "volume": 10_000_000,
                    })
                cursor -= timedelta(days=1)

            rows.reverse()
            results[sym] = rows

        return results


# ==============================================================================
# 4. SELETTORE PROVIDER (Sceglie quale delle due modalità attivare)
# ==============================================================================

def get_market_provider():
    mode = os.getenv("MARKET_PROVIDER", "yfinance").strip().lower()
    if mode == "mock":
        return MockMarketDataAdapter()
    return YFinanceAdapter()