-- Schema database dedicato per il microservizio portfolio (db-portfolio).
-- Script idempotente: rieseguibile senza errori su PostgreSQL 17.
-- Tutti gli importi sono espressi come BIGINT in decimi di millesimo di USD (10^-4 USD).
-- Capitale iniziale: 10000.0000 USD = 100000000.

CREATE TABLE IF NOT EXISTS portfolios (
    user_id UUID PRIMARY KEY, --chiave univoca (identifica proprietario)
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'FROZEN')), 
    cash_scaled BIGINT NOT NULL DEFAULT 100000000 CHECK (cash_scaled >= 0), --saldo positivo
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), --data creazione
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), --data ultimo aggiornamento
    frozen_at TIMESTAMPTZ NULL, --data congelamento
    CONSTRAINT chk_portfolios_frozen_consistency CHECK ( --il database rifiuta qualsiasi riga in cui status e frozen_at non siano d'accordo.
        (status = 'ACTIVE' AND frozen_at IS NULL)
        OR (status = 'FROZEN' AND frozen_at IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS positions (
    user_id UUID NOT NULL REFERENCES portfolios(user_id) ON DELETE RESTRICT, --impedisce di eliminare un portafoglio se ci sono ancora posizioni collegate.
    symbol TEXT NOT NULL CHECK (
        symbol = UPPER(TRIM(symbol))
        AND LENGTH(symbol) BETWEEN 1 AND 16
    ),
    quantity BIGINT NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, symbol) -- 2 chiavi perché un utente può possedere più titoli, ma per ciascun titolo deve esserci una sola riga.
);

-- Tabella di idempotenza Livello 2 (Invariante 2):
-- letta e scritta nella stessa transazione ACID di portfolios e positions.
-- Nessuna FK verso portfolios per poter registrare anche rifiuti su portafoglio mancante.
CREATE TABLE IF NOT EXISTS applied_orders (
    order_id UUID PRIMARY KEY, --garantisce che uno stesso ordine non possa essere registrato due volte.
    user_id UUID NOT NULL,
    symbol TEXT NOT NULL CHECK (
        symbol = UPPER(TRIM(symbol))
        AND LENGTH(symbol) BETWEEN 1 AND 16
    ),
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity BIGINT NOT NULL CHECK (quantity > 0),
    unit_price_scaled BIGINT NOT NULL CHECK (unit_price_scaled > 0),
    total_amount_scaled BIGINT NOT NULL CHECK (total_amount_scaled >= 0),
    status TEXT NOT NULL CHECK (status IN ('EXECUTED', 'REJECTED')),
    reason TEXT NOT NULL DEFAULT '',
    resulting_cash_scaled BIGINT NOT NULL DEFAULT 0 CHECK (resulting_cash_scaled >= 0),
    resulting_position_qty BIGINT NOT NULL DEFAULT 0 CHECK (resulting_position_qty >= 0),
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_applied_orders_user_id
    ON applied_orders (user_id, applied_at DESC);
