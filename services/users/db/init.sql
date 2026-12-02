-- Schema database dedicato per il microservizio users (db-users).
-- Script idempotente: rieseguibile senza errori su PostgreSQL 17.

CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY,
    email TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DELETED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ NULL,
    -- Hook predisposto per la politica autonoma di Data Retention (6-24 mesi):
    -- valorizzato al Soft Delete con deleted_at + INTERVAL '12 months' (o config)
    -- per consentire pulizia/anonimizzazione batch periodica senza impattare altri servizi.
    retention_expires_at TIMESTAMPTZ NULL,
    CONSTRAINT chk_users_deleted_consistency CHECK (
        (status = 'ACTIVE' AND deleted_at IS NULL)
        OR (status = 'DELETED' AND deleted_at IS NOT NULL)
    )
);

-- Unicita email garantita solo tra utenti ACTIVE (case-insensitive),
-- permettendo eventuale re-iscrizione futura dopo cancellazione logica.
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_active_email
    ON users (LOWER(email))
    WHERE status = 'ACTIVE';

-- Indice parziale a supporto di futuri job di Data Retention.
CREATE INDEX IF NOT EXISTS idx_users_retention_expires_at
    ON users (retention_expires_at)
    WHERE status = 'DELETED' AND retention_expires_at IS NOT NULL;
