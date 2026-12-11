# Relazione Tecnica — Paper Trading Platform (Homework 1)

**Corso:** Distributed Systems & Big Data — a.a. 2026/2027 (DIEEI, Università di Catania)
**Componenti:** Antonino Cipolla (1000044815), Matilde Coco (1000100119), Alessio Di Mare (1000032348)

---

## 1. Architettura e scelte progettuali

La piattaforma è composta da quattro microservizi stateless in **Python 3.12 / FastAPI + SQLAlchemy 2**, gestiti tramite Docker Compose: `users` (`8001`), `market-data` (`8002`), `portfolio` (`8003` REST, `50051` gRPC) e `orders` (`8004`). Ogni servizio adotta una struttura a tre layer (`main`/`schemas` -> `service` -> `repository`/`models`) ed è collegato a una propria istanza **PostgreSQL 17** (`db-users`, `db-market`, `db-portfolio`, `db-orders`) su una rete Docker dedicata `internal: true`. I quattro servizi comunicano sulla rete `default`; la porta gRPC `50051` di `portfolio` è accessibile solo sulla rete interna Docker (non esposta sull'host), così solo `orders` può invocarla. Tutti i servizi stampano log in formato JSON su `stdout` e propagano un identificativo univoco di richiesta (`X-Request-ID` sugli header HTTP e `x-request-id` in minuscolo nei metadata gRPC, come richiesto da HTTP/2) per tracciare facilmente una chiamata tra più container.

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

1. **Database per Service vs DB condiviso:** usare un solo DB avrebbe semplificato le query tra tabelle, ma avrebbe reso i servizi dipendenti dallo stesso schema e dalle stesse risorse. Separare i 4 DB isola ogni microservizio; poiché non è possibile usare Foreign Key tra DB diversi, la coerenza tra servizi viene mantenuta tramite chiamate API (REST e gRPC).
2. **Interi scalati (`10^-4 USD`) invece di `float`/`double`:** tutti gli importi monetari sono salvati come numeri interi (`BIGINT` su PostgreSQL e `int64` in gRPC) in decimi di millesimo di dollaro (`1.0000 USD = 10000`, saldo iniziale `10000.0000 USD = 100000000`). Non usiamo `float` per evitare errori di arrotondamento binario (come `0.1 + 0.2 != 0.3`) che violerebbero l'Invariante 3. Gli importi vengono convertiti in formato decimale solo nelle risposte JSON verso il client.
3. **Soft Delete + Freeze sincrono (invece di cancellazione fisica):** quando viene chiamato `DELETE /users/{user_id}`, `users` non cancella fisicamente i dati dai 4 database (e non usa un *Two-Phase Commit*, complesso e fragile). Prima congela il portafoglio chiamando `portfolio`, poi marca l'utente come `DELETED` salvando `deleted_at` e una scadenza di conservazione di 12 mesi (`retention_expires_at`). Congelando subito il portafoglio (`FROZEN`), `orders` non deve nemmeno interrogare `users` ad ogni ordine per verificare che l'utente sia ancora attivo. Grazie all'indice univoco parziale `uq_users_active_email` (`WHERE status = 'ACTIVE'`), la stessa email può essere riutilizzata per una nuova registrazione con un nuovo `user_id` senza toccare i vecchi dati.
4. **gRPC + REST sincroni:** la chiamata interna `orders -> portfolio` (`ApplyOrder`) usa gRPC con Protobuf (`int64`), perché è veloce, compatta e fortemente tipizzata; le API esterne e le letture usano invece REST/JSON per semplicità.
5. **Gestione delle connessioni DB (Legge di Little):** ogni servizio usa un pool limitato a 10 connessioni (`pool_size=5, max_overflow=5`) e chiude esplicitamente la sessione (`session.close()`) prima di fare qualsiasi chiamata HTTP o gRPC verso l'esterno. Così una connessione al database resta occupata solo per i pochi millisecondi delle query locali e un rallentamento di rete non rischia di esaurire tutte le connessioni del pool.

---

## 2. Chiamate remote, semantica dei fallimenti e idempotenza

Le chiamate inter-servizio (`orders -> market-data`, `orders -> portfolio`, `portfolio -> users`, `users -> portfolio`) usano **timeout fisso `2.0s`** e **massimo 1 retry dopo `0.2s`**, solo su errori transitori di trasporto o timeout. Risposte deterministiche (`404`, `409`, `422`, rifiuti `REJECTED`) non vengono mai ritentate per evitare amplificazione di carico. Verso Yahoo Finance (`yfinance`), `market-data` usa timeout `10.0s` con 1 retry (`0.2s`) su `ProviderError`.

I retry possono far arrivare la stessa richiesta più di una volta (semantica *at-least-once*). Combinandoli con ricevitori idempotenti si ottiene però un effetto *effectively-once* sullo stato: ogni operazione modifica i dati al massimo una volta (Invariante 2).

**Doppia protezione su `POST /orders` -> `ApplyOrder`:**

1. **Lato `orders` (`Idempotency-Key`):** il client invia un header `Idempotency-Key` (UUIDv4). Non usiamo l'hash del messaggio come chiave, altrimenti un utente non potrebbe inviare due ordini identici in momenti diversi. `orders` salva però `UNIQUE(idempotency_key)` insieme al `payload_hash` (SHA-256):
   1. se la stessa chiave arriva con lo stesso payload e l'ordine è già concluso (`EXECUTED` o `REJECTED`), risponde `201` con l'esito già salvato (stesso `order_id`, senza toccare di nuovo il portafoglio);
   2. se la stessa chiave viene riusata con un payload diverso, risponde `409 Conflict`.
2. **Ripresa dopo un guasto (*Forward Recovery*) e lato `portfolio`:** prima della chiamata gRPC, `orders` salva l'ordine in stato `PENDING` (`commit()` + `session.close()`). Se la chiamata gRPC va in timeout o cade, quando il client riprova con la stessa `Idempotency-Key`, `orders` riprende l'ordine `PENDING` e reinvia `ApplyOrder` usando lo **stesso `order_id`**. In `portfolio`, la tabella `applied_orders` viene letta e scritta nella stessa transazione ACID di `portfolios` e `positions`: se l'`order_id` è già presente, restituisce subito l'esito salvato senza riapplicare l'ordine.

**Idempotenza e *Forward Recovery* su `DELETE /users/{user_id}`:** `users` controlla che l'utente sia attivo, chiude la sessione DB (`session.close()`), chiama prima `PATCH /portfolios/{user_id}/freeze` (idempotente: risponde `200` anche se il portafoglio è già `FROZEN`) e solo dopo conferma il Soft Delete sul proprio DB.

* Se `portfolio` è irraggiungibile, `users` risponde `503 Service Unavailable` lasciando l'utente `ACTIVE` (così la cancellazione può essere riprovata in sicurezza).
* Se `portfolio` risponde `404` (l'utente non ha mai aperto un portafoglio), il Soft Delete viene completato normalmente.

**Altre operazioni idempotenti e isolamento dei guasti:** sono idempotenti anche `DELETE /watchlists/{user_id}/{symbol}` e gli aggiornamenti dei prezzi tramite `ON CONFLICT DO UPDATE` su `daily_prices` e `symbol_sync_status`. Infine, se `market-data` o `portfolio` sono irraggiungibili, `POST /orders` risponde `503`, mentre le letture (`GET /orders/{order_id}` e `GET /users/{user_id}/orders`) continuano a funzionare normalmente.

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

**Ordini paralleli sullo stesso portafoglio (Invarianti 1 e 3):** se arrivano più richieste contemporanee per lo stesso utente (es. 10 `BUY` paralleli da oltre 6.000 USD su un saldo di 10.000 USD), `portfolio` blocca la riga del portafoglio tramite `SELECT ... FOR UPDATE` dentro una singola transazione PostgreSQL.

* Le richieste dello stesso utente vengono messe in fila una alla volta sul lock, mentre utenti diversi continuano a lavorare in parallelo.  
* La prima richiesta controlla il saldo, aggiorna `portfolios` e `positions`, registra l'ordine in `applied_orders` e fa `COMMIT`; le successive leggono il saldo già scalato e vengono rifiutate (`REJECTED`, `INSUFFICIENT_CASH`).  
* Come ulteriore garanzia, i vincoli `CHECK (cash_scaled >= 0)` e `CHECK (quantity >= 0)` impediscono al database di accettare saldi o quantità negative.

**Ordine simultaneo a `DELETE /users/{user_id}`:** `ApplyOrder` e `PATCH /portfolios/{user_id}/freeze` usano lo stesso lock sulla riga `portfolios`. Di conseguenza, uno dei due passa prima dell'altro: o l'ordine si conclude prima del congelamento, oppure vede `status = 'FROZEN'` e viene rifiutato (`PORTFOLIO_FROZEN`).

**Retry paralleli dello stesso ordine (Invariante 2):**

* in `orders`, se due `POST /orders` identici arrivano nello stesso istante con la stessa `Idempotency-Key`, il vincolo unico `uq_orders_idempotency_key` fa passare un solo inserimento; la seconda richiesta intercetta `IntegrityError` e rilegge l'ordine già creato;  
* in `portfolio`, se due `ApplyOrder` con lo stesso `order_id` arrivano insieme, la tabella `applied_orders` (controllata sia prima sia dopo il lock sul portafoglio, con `order_id` chiave primaria) garantisce che l'ordine venga applicato una sola volta.

**Altri conflitti gestiti dal database:** email attiva duplicata (`uq_users_active_email` -> `409`), doppio portafoglio per lo stesso utente (`PK(user_id)` -> `409`), simbolo duplicato in watchlist (`PK(user_id, symbol)` -> `409`) e sincronizzazioni concorrenti dei prezzi gestite con `ON CONFLICT DO UPDATE` su `daily_prices` e `symbol_sync_status`.

---

## 4. Fonte esterna

`market-data` incapsula la sorgente prezzi dietro un adapter (`MARKET_PROVIDER=yfinance|mock`): `YFinanceAdapter` usa Yahoo Finance con `auto_adjust=False` per chiusure reali non rettificate, mentre `MockMarketDataAdapter` genera serie deterministiche per test offline.

Il container gira con `--workers 1` così `APScheduler` esegue un solo job giornaliero alle **`22:15 Europe/Rome`** (`16:15 America/New_York`, dopo chiusura NYSE; il filtro scarta il giorno corrente solo prima delle `16:00` NY). Un backfill di **30 giorni** avviene on-demand (dopo `session.close()`) solo al primo inserimento in watchlist di un simbolo assente da `daily_prices`, mentre `POST /sync` forza la sincronizzazione manuale. Grazie a `SELECT DISTINCT symbol FROM watchlist_items` e alle richieste batch multi-ticker di `yfinance`, a regime il sistema esegue **1 sola chiamata esterna al giorno** (più 1 una tantum per nuovo simbolo), restando molto sotto i limiti pubblici di Yahoo Finance e compatibile anche con piani gratuiti ristretti (es. Twelve Data).

`GET /prices/{symbol}/latest` e `/average` leggono **solo da `db-market`**, isolando `POST /orders` da guasti esterni. Se la raccolta fallisce dopo il retry (`0.2s`), `market-data` applica **Stale-if-Error**: mantiene l'ultima chiusura valida in `daily_prices` e imposta `last_sync_status = 'FAILED'` in `symbol_sync_status` (se manca qualsiasi prezzo, `GET /prices` risponde `404` e `orders` rifiuta con `422`). In caso di fallimento o giorni festivi/saltati, il client rileva subito la freschezza del dato tramite **`price_date`** (data effettiva della chiusura, salvata anche nell'ordine) e **`is_stale`** (`true` se l'ultimo sync del simbolo è fallito).

---
