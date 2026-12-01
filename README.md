# Paper Trading Platform — DSBD 2026 (Homework 1)

Piattaforma a microservizi per la simulazione di compravendita azionaria a prezzi di mercato reali (paper trading), sviluppata per il corso **Distributed Systems & Big Data (a.a. 2026/2027)** presso il DIEEI, Università di Catania.

## Architettura del Sistema

Il sistema adotta il pattern **Database per Service** su 4 microservizi autonomi containerizzati con Docker Compose, ciascuno dotato di una propria istanza dedicata di PostgreSQL 17:

| Servizio | Linguaggio / Stack | Protocollo | Database dedicato | Responsabilità principale |
| :--- | :--- | :--- | :--- | :--- |
| `users` | Python 3.12 / FastAPI | REST (`8001`) | `db-users` | Registrazione utenti, verifica stato e cancellazione logica (Soft Delete + freeze sincrono portafoglio) |
| `market-data` | Python 3.12 / FastAPI | REST (`8002`) | `db-market` | Watchlist utenti, raccolta giornaliera OHLCV (yfinance / mock), storico 30 giorni e medie mobili |
| `portfolio` | Python 3.12 / FastAPI + grpcio | REST (`8003`) + gRPC (`50051`) | `db-portfolio` | Apertura portafogli (10.000 USD), saldi cash, posizioni azionarie e applicazione atomica ordini |
| `orders` | Python 3.12 / FastAPI | REST (`8004`) | `db-orders` | Ricezione ordini idempotenti (`Idempotency-Key`), caching TTL prezzi, retry selettivo e storico esiti |

La chiamata critica `orders -> portfolio` utilizza obbligatoriamente **gRPC** con aritmetica monetaria esatta in decimi di millesimo di USD (`10^-4 USD`).

## Struttura del Repository

```text
.
├── proto/                 # Contratti Protobuf condivisi (portfolio.proto)
├── services/
│   ├── users/             # Microservizio gestione utenti (Python)
│   ├── market-data/       # Microservizio prezzi OHLCV e watchlist (Python)
│   ├── portfolio/         # Microservizio portafogli e saldi (Python - REST + gRPC)
│   └── orders/            # Microservizio orchestrazione ordini (Python)
├── scripts/               # Script di verifica end-to-end degli invarianti
├── .env.example           # Variabili d'ambiente di riferimento
├── .gitignore
├── docker-compose.yml     # Orchestrazione completa (in fase di predisposizione - WP0)
├── README.md
└── REPORT.md              # Relazione tecnica di consegna (max 3 pagine + diagrammi)
```

## Avvio con Docker Compose

*(Sezione da completare al completamento di WP0/WP6 con i comandi `docker compose up --build -d` per `MARKET_PROVIDER=mock` e `MARKET_PROVIDER=yfinance`.)*

## Documentazione API

*(Sezione da completare al termine dello sviluppo dei 4 microservizi con tabella endpoint ed esempi `curl`.)*

## Verifica degli Invarianti

*(Sezione da completare con le istruzioni di esecuzione della suite automatica in `scripts/` per verificare saldi non negativi, idempotenza e conservazione del cash.)*
