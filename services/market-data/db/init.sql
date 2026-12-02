-- Schema database dedicato per il microservizio market-data (db-market).
-- Script idempotente: rieseguibile senza errori su PostgreSQL 17.
-- Tutti i prezzi OHLC sono memorizzati in BIGINT scalati a 10^-4 USD (vietato float/double).

CREATE TABLE IF NOT EXISTS watchlist_items (
    user_id UUID NOT NULL,
    symbol TEXT NOT NULL CHECK (
        symbol = UPPER(TRIM(symbol))
        AND LENGTH(symbol) BETWEEN 1 AND 16
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, symbol)
);

CREATE INDEX IF NOT EXISTS idx_watchlist_items_symbol
    ON watchlist_items (symbol);

CREATE TABLE IF NOT EXISTS daily_prices (
    id BIGSERIAL PRIMARY KEY,
    symbol TEXT NOT NULL CHECK (
        symbol = UPPER(TRIM(symbol))
        AND LENGTH(symbol) BETWEEN 1 AND 16
    ),
    trading_date DATE NOT NULL,
    open_price_scaled BIGINT NOT NULL CHECK (open_price_scaled >= 0),
    high_price_scaled BIGINT NOT NULL CHECK (high_price_scaled >= 0),
    low_price_scaled BIGINT NOT NULL CHECK (low_price_scaled >= 0),
    close_price_scaled BIGINT NOT NULL CHECK (close_price_scaled > 0),
    volume BIGINT NOT NULL DEFAULT 0 CHECK (volume >= 0),
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_daily_prices_symbol_date UNIQUE (symbol, trading_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_prices_symbol_date_desc
    ON daily_prices (symbol, trading_date DESC);

-- Stato di sincronizzazione per simbolo a supporto del pattern Stale-if-Error.
CREATE TABLE IF NOT EXISTS symbol_sync_status (
    symbol TEXT PRIMARY KEY CHECK (
        symbol = UPPER(TRIM(symbol))
        AND LENGTH(symbol) BETWEEN 1 AND 16
    ),
    last_sync_status TEXT NOT NULL DEFAULT 'OK' CHECK (last_sync_status IN ('OK', 'FAILED')),
    last_sync_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_successful_sync_at TIMESTAMPTZ NULL,
    last_error TEXT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
