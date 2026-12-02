-- Schema database dedicato per il microservizio orders (db-orders).
-- Script idempotente: rieseguibile senza errori su PostgreSQL 17.
-- Tutti i prezzi e importi sono BIGINT scalati a 10^-4 USD (vietato float/double).

CREATE TABLE IF NOT EXISTS orders (
    order_id UUID PRIMARY KEY,
    idempotency_key UUID NOT NULL,
    payload_hash TEXT NOT NULL,
    user_id UUID NOT NULL,
    symbol TEXT NOT NULL CHECK (
        symbol = UPPER(TRIM(symbol))
        AND LENGTH(symbol) BETWEEN 1 AND 16
    ),
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity BIGINT NOT NULL CHECK (quantity > 0),
    price_scaled BIGINT NULL CHECK (price_scaled IS NULL OR price_scaled > 0),
    total_amount_scaled BIGINT NULL CHECK (total_amount_scaled IS NULL OR total_amount_scaled >= 0),
    price_date DATE NULL,
    is_stale BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'EXECUTED', 'REJECTED')),
    rejection_reason TEXT NULL,
    resulting_cash_scaled BIGINT NULL CHECK (resulting_cash_scaled IS NULL OR resulting_cash_scaled >= 0),
    resulting_position_qty BIGINT NULL CHECK (resulting_position_qty IS NULL OR resulting_position_qty >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_orders_idempotency_key UNIQUE (idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_orders_user_id_created_at
    ON orders (user_id, created_at DESC);
