# Relazione Tecnica — Paper Trading Platform (Homework 1)

**Corso:** Distributed Systems & Big Data — a.a. 2026/2027 (DIEEI, Università di Catania)
**Componenti:** [Nome Cognome - Matricola], [Nome Cognome - Matricola], [Nome Cognome - Matricola]

---

## 1. Architettura e scelte progettuali

La piattaforma è composta da quattro microservizi stateless in **Python 3.12 / FastAPI + SQLAlchemy 2**, orchestrati con Docker Compose: `users` (`8001`), `market-data` (`8002`), `portfolio` (`8003` REST, `50051` gRPC) e `orders` (`8004`). Ogni servizio adotta una struttura a tre layer (`main`/`schemas` -> `service` -> `repository`/`models`) ed è collegato a una propria istanza **PostgreSQL 17** (`db-users`, `db-market`, `db-portfolio`, `db-orders`) su una rete Docker dedicata `internal: true`. I quattro servizi comunicano sulla rete `default`; la porta gRPC `50051` non è esposta sull'host. Tutti emettono log JSON strutturati su `stdout` propagando `X-Request-ID` (HTTP) e `x-request-id` (metadata gRPC lowercase).

```mermaid
flowchart LR
    Client["Client HTTP"] -->|"REST :8001"| Users["users"]
    Client -->|"REST :8002"| Market["market-data"]
    Client -->|"REST :8003"| Portfolio["portfolio"]
    Client -->|"REST :8004"| Orders["orders"]

    Users -->|"PATCH /freeze :8003"| Portfolio
    Portfolio -->|"GET /users :8001"| Users
    Orders -->|"GET /prices/latest :8002"| Market
    Orders -->|"gRPC ApplyOrder :50051"| Portfolio
    Market -->|"yfinance / mock"| Ext["Fonte Esterna"]

    Users -.->|"users-db (internal)"| DbUsers["db-users (PG17)"]
    Market -.->|"market-db (internal)"| DbMarket["db-market (PG17)"]
    Portfolio -.->|"portfolio-db (internal)"| DbPortfolio["db-portfolio (PG17)"]
    Orders -.->|"orders-db (internal)"| DbOrders["db-orders (PG17)"]
```

Scelte architetturali principali e alternative scartate:

1. **Database per Service vs DB condiviso:** un DB unico avrebbe semplificato i join, ma accoppiato gli schemi creando contesa di lock tra domini. I quattro DB separati garantiscono autonomia; in assenza di Foreign Key cross-DB, la coerenza è gestita via API.
2. **Taglio della dipendenza `orders -> users`:** durante `POST /orders`, `orders` non interroga `users`. Poiché `portfolio` verifica l'utente `ACTIVE` in apertura (`POST /portfolios`) e viene congelato sincronamente alla cancellazione (`FROZEN`), lo stato `ACTIVE` del portafoglio garantisce transitivamente l'utente, riducendo latenza e punti di guasto sul percorso critico.
3. **Aritmetica intera `10^-4 USD` vs `float`/`double`:** tutti gli importi usano `BIGINT` in DB e `int64` in Protobuf espressi in decimi di millesimo di dollaro (`1.0000 USD = 10000`, capitale iniziale `10000.0000 USD = 100000000`). È stato scartato `float` IEEE 754 per evitare errori di arrotondamento binario contrari all'**Invariante 3**; la conversione decimale avviene solo nei DTO JSON.
4. **Soft Delete + Freeze sincrono vs Hard Delete / 2PC:** su `DELETE /users/{user_id}`, `users` evita sia cancellazioni a cascata su 4 DB sia un 2PC fragile: dopo il freeze su `portfolio`, imposta `status = 'DELETED'`, `deleted_at` e `retention_expires_at` (`NOW() + 12 mesi`). Ciò preserva l'audit per l'Invariante 3, distingue utenti mancanti (`404`) da già cancellati (`409`) e, tramite l'indice parziale `uq_users_active_email` (`WHERE status = 'ACTIVE'`), consente nuove registrazioni con un nuovo `user_id` senza alterare lo storico chiuso.
5. **Comunicazione sincrona gRPC + REST vs message broker:** `orders -> portfolio` (`ApplyOrder`) usa gRPC (HTTP/2, Protobuf in `int64`), mentre API esterne e letture usano REST/JSON. Scartato un broker asincrono perché l'ordine richiede esito sincrono immediato.
6. **Igiene connessioni (Legge di Little):** pool limitato (`pool_size=5, max_overflow=5`) e chiamata esplicita `session.close()` **prima** di ogni richiesta remota HTTP/gRPC o esterna, evitando che attese di rete blocchino connessioni DB.

---

## 2. Chiamate remote, semantica dei fallimenti e idempotenza

Le chiamate inter-servizio (`orders -> market-data`, `orders -> portfolio`, `portfolio -> users`, `users -> portfolio`) usano **timeout fisso `2.0s`** e **massimo 1 retry dopo `0.2s`**, solo su errori transitori di trasporto o timeout (`httpx.TransportError`/`TimeoutException`, gRPC `UNAVAILABLE`/`DEADLINE_EXCEEDED`). Risposte deterministiche (`404`, `409`, `422`, rifiuti `REJECTED`) non vengono mai ritentate per evitare amplificazione di carico. Verso Yahoo Finance (`yfinance`), `market-data` usa timeout `10.0s` con 1 retry (`0.2s`) su `ProviderError`.

Il retry applica una semantica **at-least-once** sul trasporto; combinandolo con ricevitori idempotenti si ottiene **effectively-once** sullo stato (**Invariante 2**):

1. **Doppia barriera su `POST /orders` -> `ApplyOrder`:** il client invia `Idempotency-Key` (UUIDv4). Non si deriva la chiave come hash del messaggio perché impedirebbe ordini identici successivi; `orders` salva però anche `payload_hash` (SHA-256) con `UNIQUE(idempotency_key)`. Su replay con uguale hash e stato finale (`EXECUTED`/`REJECTED`), `orders` risponde **`201` con l'esito salvato** (stesso `order_id`, portafoglio intatto); se l'hash differisce risponde **`409 Conflict`**. Prima del gRPC, `orders` salva l'ordine `PENDING` (`commit()` + `session.close()`): se un crash o timeout interrompe la chiamata, il retry esegue **Forward Recovery** reinviando `ApplyOrder` con lo **stesso `order_id`**. In `portfolio`, `applied_orders(order_id PK)` viene letta e scritta nella stessa transazione ACID di `portfolios` e `positions`, restituendo l'esito già registrato su qualsiasi duplicato.
2. **Forward Recovery su `DELETE /users/{user_id}`:** `users` verifica l'utente attivo, chiude `session.close()`, chiama prima l'endpoint idempotente `PATCH /portfolios/{user_id}/freeze` (`200` anche se già `FROZEN`) e poi committa il Soft Delete. Se `portfolio` è down risponde **`503 Service Unavailable`** lasciando l'utente `ACTIVE`; se risponde `404` completa il Soft Delete.
3. **Altre operazioni idempotenti e guasti:** `DELETE /watchlists/{user_id}/{symbol}` e upsert `ON CONFLICT DO UPDATE` su `daily_prices` e `symbol_sync_status`. Se `market-data` o `portfolio` sono irraggiungibili, `POST /orders` risponde **`503`**, mentre `GET /orders/{order_id}` e `GET /users/{user_id}/orders` restano disponibili.

```mermaid
sequenceDiagram
    participant C as Client
    participant O as orders (db-orders)
    participant M as market-data
    participant P as portfolio (db-portfolio)

    C->>O: POST /orders (Idempotency-Key)
    O->>O: Check idempotency_key + payload_hash
    alt Gia EXECUTED/REJECTED (stesso hash)
        O-->>C: 201 Esito memorizzato
    else Nuovo ordine
        O->>O: session.close()
        O->>M: GET /prices/{symbol}/latest (timeout 2s, max 1 retry)
        M-->>O: close_price_scaled, price_date, is_stale
        O->>O: Salva PENDING + commit() + session.close()
        O->>P: gRPC ApplyOrder(order_id) (timeout 2s, max 1 retry)
        P->>P: TX ACID: applied_orders -> FOR UPDATE -> update -> commit
        P-->>O: EXECUTED o REJECTED
        O->>O: Finalizza ordine + commit()
        O-->>C: 201 OrderOut
    end
```

---

## 3. Richieste concorrenti

I worker HTTP e gRPC sono privi di stato mutabile condiviso in RAM: ogni conflitto concorrente è arbitrato dalle transazioni ACID di PostgreSQL.

1. **Ordini paralleli sullo stesso portafoglio (Invarianti 1 e 3):** con richieste simultanee sullo stesso utente (es. 10 `BUY` paralleli >6.000 USD su saldo 10.000 USD), `portfolio.apply_order` acquisisce in una singola transazione un **row-level lock esclusivo** tramite `SELECT ... FOR UPDATE` su `portfolios` (`WHERE user_id = ...`). Le richieste sullo stesso `user_id` si serializzano sul lock (utenti diversi procedono in parallelo): la prima verifica `cash_scaled >= total`, aggiorna `portfolios` e `positions`, inserisce in `applied_orders` e fa commit; le altre leggono il saldo aggiornato e terminano `REJECTED` (`INSUFFICIENT_CASH`). I vincoli `CHECK (cash_scaled >= 0)` e `CHECK (quantity >= 0)` blindano l'invariante su DB.
2. **Prevenzione deadlock:** `ApplyOrder` blocca sempre nell'**ordine canonico `portfolios` prima di `positions`**, e `freeze_portfolio` blocca solo `portfolios`, escludendo attese circolari.
3. **Ordine concorrente a `DELETE /users/{user_id}`:** `ApplyOrder` e `PATCH /portfolios/{user_id}/freeze` si serializzano sulla riga `portfolios`: o l'ordine termina prima del freeze, oppure trova `status = 'FROZEN'` e viene rifiutato (`PORTFOLIO_FROZEN`).
4. **Retry paralleli dello stesso ordine (Invariante 2):** in `orders`, due `POST /orders` simultanei con identica `Idempotency-Key` competono su `uq_orders_idempotency_key` (`IntegrityError` gestita rileggendo il vincitore); in `portfolio`, due `ApplyOrder` paralleli con stesso `order_id` sono risolti dal doppio check su `applied_orders` (prima e dopo `lock_portfolio`) e dalla PK `applied_orders(order_id)`.
5. **Conflitti di creazione e sync:** email attiva duplicata (`uq_users_active_email` -> `409`), portafoglio duplicato (`PK(user_id)` -> `409`), simbolo duplicato in watchlist (`PK(user_id, symbol)` -> `409`) e sync concorrenti (`ON CONFLICT DO UPDATE` su `daily_prices` e `symbol_sync_status`).

---

## 4. Fonte esterna

`market-data` incapsula la sorgente prezzi dietro un adapter (`MARKET_PROVIDER=yfinance|mock`): `YFinanceAdapter` usa Yahoo Finance con `auto_adjust=False` per chiusure reali non rettificate, mentre `MockMarketDataAdapter` genera serie deterministiche per test offline.

Il container gira con `--workers 1` così `APScheduler` esegue un solo job giornaliero alle **`22:15 Europe/Rome`** (`16:15 America/New_York`, dopo chiusura NYSE; il filtro scarta il giorno corrente solo prima delle `16:00` NY). Un backfill di **30 giorni** avviene on-demand (dopo `session.close()`) solo al primo inserimento in watchlist di un simbolo assente da `daily_prices`, mentre `POST /sync` forza la sincronizzazione manuale. Grazie a `SELECT DISTINCT symbol FROM watchlist_items` e alle richieste batch multi-ticker di `yfinance`, a regime il sistema esegue **1 sola chiamata esterna al giorno** (più 1 una tantum per nuovo simbolo), restando molto sotto i limiti pubblici di Yahoo Finance e compatibile anche con piani gratuiti ristretti (es. Twelve Data).

`GET /prices/{symbol}/latest` e `/average` leggono **solo da `db-market`**, isolando `POST /orders` da guasti esterni. Se la raccolta fallisce dopo il retry (`0.2s`), `market-data` applica **Stale-if-Error**: mantiene l'ultima chiusura valida in `daily_prices` e imposta `last_sync_status = 'FAILED'` in `symbol_sync_status` (se manca qualsiasi prezzo, `GET /prices` risponde `404` e `orders` rifiuta con `422`). In caso di fallimento o giorni festivi/saltati, il client rileva subito la freschezza del dato tramite **`price_date`** (data effettiva della chiusura, salvata anche nell'ordine) e **`is_stale`** (`true` se l'ultimo sync del simbolo è fallito).

---

*Estensioni per carichi di produzione escluse per mantenere l'architettura essenziale: Circuit Breaker sulle dipendenze, cache locale dei prezzi con TTL in `orders`, load shedding / single-flight per utente davanti al DB e deadline propagation con backoff esponenziale e jitter.*
