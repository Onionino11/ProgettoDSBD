# Paper Trading Platform — DSBD 2026 (Homework 1)

Piattaforma a microservizi per la simulazione di compravendita azionaria a prezzi di mercato reali (paper trading), sviluppata per il corso **Distributed Systems & Big Data (a.a. 2026/2027)** presso il DIEEI, Università di Catania.

---

## 1. Architettura del Sistema

Il sistema adotta il pattern **Database per Service** su 4 microservizi autonomi containerizzati con Docker Compose, ciascuno connesso in esclusiva alla propria istanza di PostgreSQL 17 su una rete Docker dedicata con `internal: true` (`users-db`, `market-db`, `portfolio-db`, `orders-db`). I 4 servizi applicativi comunicano tra loro sulla rete Compose `default`.

| Servizio | Stack | Protocollo | Database dedicato | Responsabilità principale |
| :--- | :--- | :--- | :--- | :--- |
| `users` | Python 3.12 / FastAPI | REST (`8001`) | `db-users` | Registrazione utenti, verifica stato attivo e Soft Delete con freeze sincrono del portafoglio |
| `market-data` | Python 3.12 / FastAPI + APScheduler | REST (`8002`) | `db-market` | Watchlist utenti, backfill 30 giorni, raccolta giornaliera OHLCV (`yfinance` / `mock`), media mobile e Stale-if-Error |
| `portfolio` | Python 3.12 / FastAPI + grpcio | REST (`8003`) + gRPC (`50051`) | `db-portfolio` | Apertura portafogli (`10000.0000` USD), gestione saldi/posizioni e applicazione ACID degli ordini |
| `orders` | Python 3.12 / FastAPI + httpx + grpcio | REST (`8004`) | `db-orders` | Orchestrazione ordini idempotenti (`Idempotency-Key`), lettura prezzo da `market-data`, chiamata gRPC a `portfolio` e storico |

Punti architetturali chiave:
- **Comunicazione critica gRPC:** la chiamata `orders -> portfolio` utilizza obbligatoriamente gRPC (`PortfolioService.ApplyOrder` su porta interna `50051`, non esposta sull'host) con propagazione del metadata lowercase `x-request-id`.
- **Scala monetaria unica (`10^-4 USD`):** tutti gli importi monetari in DB, gRPC e calcoli interni sono interi `BIGINT` / `int64` espressi in decimi di millesimo di dollaro (`1.0000 USD = 10000`, capitale iniziale `10000.0000 USD = 100000000`). È vietato l'uso di `float`/`double`; la formattazione a stringa decimale avviene solo nei DTO JSON.
- **Osservabilità uniforme:** tutti i servizi emettono log JSON strutturati su `stdout` e propagano l'header `X-Request-ID` lungo le chiamate HTTP e gRPC.

---

## 2. Struttura del Repository

```text
.
├── proto/
│   ├── Dockerfile.gen         # Immagine helper per generazione stub Python
│   └── portfolio.proto        # Contratto gRPC PortfolioService.ApplyOrder
├── services/
│   ├── users/                 # Servizio users (REST 8001) + db/init.sql
│   ├── market-data/           # Servizio market-data (REST 8002) + db/init.sql
│   ├── portfolio/             # Servizio portfolio (REST 8003 + gRPC 50051) + db/init.sql
│   └── orders/                # Servizio orders (REST 8004) + db/init.sql
├── templates/
│   └── observability/         # Template condiviso per X-Request-ID e log JSON
├── scripts/
│   ├── gen_proto.py           # Rigenerazione stub gRPC nei servizi
│   └── check_apply_order.py   # Smoke test diretto gRPC ApplyOrder
├── .env.example               # Riferimento variabili d'ambiente
├── .gitignore
├── docker-compose.yml         # Orchestrazione completa dei 4 servizi + 4 DB
├── README.md
└── REPORT.md                  # Relazione tecnica di consegna
```

---

## 3. Avvio, Gestione e Interfacce Web (`/docs`)

### Prerequisiti
- Docker Engine / Docker Desktop con Docker Compose v2.
- Non è necessario creare `.env`: `docker-compose.yml` definisce fallback predefiniti per tutte le variabili elencate in `.env.example`.

### Avvio dello stack

**Modalità offline deterministica (`MARKET_PROVIDER=mock`, default):**

PowerShell (Windows):
```powershell
$env:MARKET_PROVIDER='mock'; docker compose up --build -d
```

Bash (Linux/macOS):
```bash
MARKET_PROVIDER=mock docker compose up --build -d
```

**Modalità con dati reali Yahoo Finance (`MARKET_PROVIDER=yfinance`):**

PowerShell (Windows):
```powershell
$env:MARKET_PROVIDER='yfinance'; docker compose up --build -d
```

Bash (Linux/macOS):
```bash
MARKET_PROVIDER=yfinance docker compose up --build -d
```

### Interfacce Web Swagger UI (`/docs`)
Ogni microservizio espone la documentazione interattiva OpenAPI / Swagger UI utilizzabile direttamente dal browser:
- `users`: http://localhost:8001/docs
- `market-data`: http://localhost:8002/docs
- `portfolio`: http://localhost:8003/docs
- `orders`: http://localhost:8004/docs

### Comandi operativi utili
```powershell
# Verificare lo stato healthy di tutti gli 8 container
docker compose ps

# Seguire i log JSON in tempo reale
docker compose logs -f

# Tracciare una singola richiesta distribuita tramite X-Request-ID
docker compose logs orders market-data portfolio | Select-String "demo-trace-001"

# Ispezionare direttamente le tabelle dei 4 database isolati
docker compose exec -T db-users psql -U users_app -d users_db -c "SELECT user_id, email, status, deleted_at, retention_expires_at FROM users;"
docker compose exec -T db-market psql -U market_app -d market_db -c "SELECT * FROM watchlist_items; SELECT * FROM symbol_sync_status;"
docker compose exec -T db-portfolio psql -U portfolio_app -d portfolio_db -c "SELECT * FROM portfolios; SELECT * FROM positions; SELECT order_id, symbol, side, quantity, status, reason FROM applied_orders;"
docker compose exec -T db-orders psql -U orders_app -d orders_db -c "SELECT order_id, symbol, side, quantity, status, rejection_reason FROM orders;"

# Fermare i container mantenendo i volumi dei DB
docker compose down

# Fermare i container e azzerare completamente i database (reset pulito)
docker compose down -v
```

### Rigenerazione degli stub gRPC (opzionale)
Gli stub Python generati da `proto/portfolio.proto` sono già committati in `services/portfolio/app/proto/` e `services/orders/app/proto/`, quindi **non è necessario** eseguire alcun passaggio prima di `docker compose up --build`.

Solo in caso di modifica a `proto/portfolio.proto`, rigenerare gli stub per entrambi i servizi con:
```powershell
# Modalità consigliata in container (usa proto/Dockerfile.gen, non richiede grpcio-tools locale)
python scripts/gen_proto.py

# Modalità locale (se grpcio-tools è già installato nell'ambiente Python corrente)
python scripts/gen_proto.py --local
```
Lo script esegue `grpc_tools.protoc` verso `portfolio` e `orders`, converte automaticamente l'import assoluto generato da `protoc` in import relativo di package (`from . import portfolio_pb2`) e verifica in un sottoprocesso isolato che gli stub siano importabili.

---

## 4. Scelte Progettuali e Comportamenti Intenzionali

Questa sezione documenta le decisioni architetturali adottate nei 4 servizi e spiega perché determinati comportamenti osservabili dalle API sono intenzionali.

### 4.1 Idempotenza su `POST /orders` (`Idempotency-Key`)
- **Chiave generata dal client (non dal server):** solo il client conosce l'intenzione dell'utente e può distinguere un **retry di rete** dopo un timeout da un **secondo ordine volontario** identico al precedente. In produzione la chiave UUIDv4 viene generata automaticamente dal frontend al click di conferma; in assenza di frontend, viene passata dal client HTTP (`curl`, script o Swagger UI `/docs`).
- **Perché la chiave NON è un hash del messaggio:** derivare la `Idempotency-Key` come hash del solo payload (`user_id`, `symbol`, `side`, `quantity`) impedirebbe a un utente di eseguire due acquisti uguali in momenti diversi (e l'uso di finestre temporali introdurrebbe doppi addebiti ai bordi o falsi duplicati su ordini paralleli). L'hash SHA-256 del body (`payload_hash`) viene invece calcolato **lato server in aggiunta alla `Idempotency-Key`** per rilevare usi impropri della stessa chiave con parametri diversi.
- **Perché un retry idempotente restituisce `201 Created` e NON un codice di errore:** se il client ripete `POST /orders` con la stessa `Idempotency-Key` e lo stesso payload (tipicamente perché non ha mai ricevuto la prima risposta a causa di un timeout o di una disconnessione), il server non segnala un errore ma restituisce **`201` con l'esito già memorizzato** (stesso `order_id`, saldo risultante immutato), senza applicare nuovamente l'ordine al portafoglio. Se l'ordine era rimasto interrotto in stato `PENDING`, il server esegue automaticamente il **Forward Recovery** invocando `portfolio.ApplyOrder` con lo stesso `order_id` (deduplicato in `applied_orders`). L'errore **`409 Conflict`** è riservato esclusivamente al caso anomalo in cui la stessa `Idempotency-Key` venga riutilizzata con un `payload_hash` diverso.
- **Gestione degli ordini `REJECTED`:**
  - Se `portfolio` rifiuta l'ordine per regole di dominio (`INSUFFICIENT_CASH`, `INSUFFICIENT_SHARES`, `PORTFOLIO_FROZEN`, `PORTFOLIO_NOT_FOUND`), la risorsa ordine viene comunque registrata in `db-orders` per audit e restituita con `201` (`status: "REJECTED"` e `rejection_reason` valorizzato).
  - Se `market-data` risponde `404` (nessun prezzo memorizzato per il simbolo), `orders` registra comunque l'ordine come `REJECTED` e risponde **`422 Unprocessable Entity`**.

### 4.2 Soft Delete degli Utenti, Freeze Sincrono e Nuova Registrazione
- **Perché il Soft Delete (`DELETE /users/{user_id}`):** lo scopo principale non è il ripristino dell'account, ma:
  1. evitare cancellazioni distribuite a cascata su 4 database separati privi di Foreign Key cross-DB;
  2. preservare lo storico finanziario in `db-portfolio` e `db-orders` necessario a verificare l'**Invariante 3** (conservazione del cash) e i log di audit;
  3. gestire la compliance di retention valorizzando `deleted_at` e `retention_expires_at` (`NOW() + 12 mesi`);
  4. distinguere un utente mai esistito (`404 Not Found`) da uno già cancellato (`409 Conflict`).
- **Ordine sicuro (Forward Recovery):** `DELETE /users/{user_id}` verifica che l'utente sia `ACTIVE`, **chiude la sessione DB** (`session.close()`), chiama in modo sincrono l'endpoint idempotente `PATCH /portfolios/{user_id}/freeze` (`timeout=2.0s`, max 1 retry) e **solo dopo** esegue il commit locale di `status = 'DELETED'`. Se `portfolio` è irraggiungibile risponde **`503 Service Unavailable`** lasciando l'utente `ACTIVE`; se `portfolio` risponde `404` (utente che non aveva mai aperto un portafoglio) completa comunque il Soft Delete.
- **Perché la re-iscrizione con la stessa email assegna un nuovo `user_id`:** la tabella `users` usa l'indice parziale `uq_users_active_email` (`UNIQUE (LOWER(email)) WHERE status = 'ACTIVE'`). Dopo la cancellazione l'email torna quindi registrabile, ma genera un **nuovo `user_id`** e un nuovo portafoglio indipendente, lasciando il vecchio `user_id` legato in modo immutabile al vecchio portafoglio `FROZEN` e ai suoi ordini storici. Un eventuale recupero dell'account precedente richiederebbe un flusso esplicito lato backend (`restore` + `unfreeze` coordinati), non una gestione solo frontend.

### 4.3 Prezzi Serviti Solo per Simboli in Watchlist (`market-data`)
- `GET /prices/{symbol}/latest` legge esclusivamente dal database locale `db-market` e non chiama `yfinance` al volo durante `POST /orders`.
- Questa separazione protegge la latenza del percorso critico degli ordini (`timeout=2.0s`), consente di applicare il pattern **Stale-if-Error** se la fonte esterna fallisce e mantiene controllato il numero di richieste verso Yahoo Finance: **1 solo backfill** storico di 30 giorni quando un simbolo assente da `daily_prices` viene aggiunto per la prima volta a una watchlist, più **1 raccolta batch giornaliera** alle `22:15 Europe/Rome` sui simboli deduplicati (`SELECT DISTINCT symbol FROM watchlist_items`).
- La tabella `daily_prices` è condivisa a livello di piattaforma: è sufficiente che almeno un utente abbia inserito il ticker in watchlist (oppure che sia stato sincronizzato) perché il prezzo sia disponibile per tutti gli ordini.

### 4.4 Concorrenza, Sessioni DB e Resilienza
- **Sessione DB mai aperta in rete:** tutti i servizi chiamano esplicitamente `session.close()` prima di ogni richiesta HTTP o gRPC verso altri servizi o provider esterni, evitando di trattenere connessioni del pool (`pool_size=5, max_overflow=5`) durante attese di I/O.
- **Concorrenza delegata a PostgreSQL:** su `portfolio`, l'intera `ApplyOrder` gira in un'unica transazione ACID con `SELECT ... FOR UPDATE` nell'ordine canonico **`portfolios` prima di `positions`** (eliminando i deadlock) e con vincoli `CHECK (cash_scaled >= 0)` e `CHECK (quantity >= 0)` a livello schema SQL.
- **Timeout e Retry essenziali:** timeout fisso `2.0s` sui client HTTP/gRPC interni, massimo **1 retry** dopo `0.2s` esclusivamente su errori di trasporto/rete/timeout (`httpx.TransportError`, `UNAVAILABLE`, `DEADLINE_EXCEEDED`) e zero retry su errori deterministici di business (`400`, `404`, `409`, `422`, portafoglio `FROZEN`, saldi insufficienti).

---

## 5. Documentazione API

| Servizio | Metodo | Endpoint | Input / Header | Risposte principali |
| :--- | :--- | :--- | :--- | :--- |
| `users` (`8001`) | `POST` | `/users` | JSON `{"email": "..."}` | `201` (`UserOut`), `409` email attiva duplicata |
| `users` (`8001`) | `GET` | `/users/{user_id}` | Path `user_id` (UUID) | `200` (`UserOut` se `ACTIVE`), `404` |
| `users` (`8001`) | `DELETE` | `/users/{user_id}` | Path `user_id` (UUID) | `200` (`status: DELETED`), `404`, `409` già cancellato, `503` |
| `users` (`8001`) | `GET` | `/health` | — | `200` `{"status": "ok"}` |
| `market-data` (`8002`) | `POST` | `/watchlists/{user_id}` | Path `user_id`, JSON `{"symbol": "..."}` | `201` (`WatchlistItemResponse`), `409` duplicato, `422` |
| `market-data` (`8002`) | `GET` | `/watchlists/{user_id}` | Path `user_id` | `200` lista item watchlist |
| `market-data` (`8002`) | `DELETE` | `/watchlists/{user_id}/{symbol}` | Path `user_id`, `symbol` | `204`, `404` |
| `market-data` (`8002`) | `GET` | `/prices/{symbol}/latest` | Path `symbol` | `200` (`close_price_scaled`, `close_price`, `price_date`, `is_stale`), `404` |
| `market-data` (`8002`) | `GET` | `/prices/{symbol}/average` | Path `symbol`, Query `days` (`1..365`, default `5`) | `200` (`average_close_scaled`, `average_close`, `days_used`, `is_stale`), `404` |
| `market-data` (`8002`) | `POST` | `/sync` | — | `200` `{"synced": [...], "failed": [...]}` |
| `market-data` (`8002`) | `GET` | `/health` | — | `200` `{"status": "ok"}` |
| `portfolio` (`8003`) | `POST` | `/portfolios` | JSON `{"user_id": "..."}` | `201` (`cash_scaled: 100000000`), `404`, `409`, `503` |
| `portfolio` (`8003`) | `GET` | `/portfolios/{user_id}` | Path `user_id` | `200` (`status`, `cash_scaled`, `cash`, `positions`), `404` |
| `portfolio` (`8003`) | `PATCH` | `/portfolios/{user_id}/freeze` | Path `user_id` | `200` (`status: FROZEN`, idempotente), `404` |
| `portfolio` (`8003`) | `GET` | `/health` | — | `200` `{"status": "ok"}` |
| `portfolio` (`50051`) | `gRPC` | `PortfolioService.ApplyOrder` | `ApplyOrderRequest` + metadata `x-request-id` | `ApplyOrderResponse` (`EXECUTED` / `REJECTED`) |
| `orders` (`8004`) | `POST` | `/orders` | Header `Idempotency-Key: <uuid>`, JSON `{"user_id","symbol","side","quantity"}` | `201` (`OrderOut`), `409` payload conflict, `422` no price, `503` |
| `orders` (`8004`) | `GET` | `/orders/{order_id}` | Path `order_id` | `200` (`OrderOut`), `404` |
| `orders` (`8004`) | `GET` | `/users/{user_id}/orders` | Path `user_id` | `200` lista `OrderOut` |
| `orders` (`8004`) | `GET` | `/health` | — | `200` `{"status": "ok"}` |

---

## 6. Esempio End-to-End (`curl`)

Esempio completo eseguibile da Bash (su PowerShell sostituire `curl` con `curl.exe`):

```bash
# 1. Registra un utente e salva l'UUID restituito
USER_ID=$(curl -s -X POST http://localhost:8001/users \
  -H "Content-Type: application/json" \
  -d '{"email": "trader@example.com"}' | python -c "import sys,json; print(json.load(sys.stdin)['user_id'])")

# 2. Aggiungi AAPL alla watchlist (esegue il backfill di 30 giorni al primo inserimento)
curl -s -X POST "http://localhost:8002/watchlists/${USER_ID}" \
  -H "Content-Type: application/json" \
  -d '{"symbol": "AAPL"}'

# 3. Consulta ultima chiusura e media mobile a 5 sedute
curl -s http://localhost:8002/prices/AAPL/latest
curl -s "http://localhost:8002/prices/AAPL/average?days=5"

# 4. Apri il portafoglio (capitale iniziale 10000.0000 USD)
curl -s -X POST http://localhost:8003/portfolios \
  -H "Content-Type: application/json" \
  -d "{\"user_id\": \"${USER_ID}\"}"

# 5. Invia un ordine BUY tracciato con X-Request-ID e Idempotency-Key
IDEM_KEY="11111111-1111-4111-8111-111111111111"
curl -s -X POST http://localhost:8004/orders \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: ${IDEM_KEY}" \
  -H "X-Request-ID: demo-trace-001" \
  -d "{\"user_id\": \"${USER_ID}\", \"symbol\": \"AAPL\", \"side\": \"BUY\", \"quantity\": 2}"

# 6. Retry idempotente (stessa Idempotency-Key e stesso body -> 201 con lo stesso order_id, nessun doppio addebito)
curl -s -X POST http://localhost:8004/orders \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: ${IDEM_KEY}" \
  -d "{\"user_id\": \"${USER_ID}\", \"symbol\": \"AAPL\", \"side\": \"BUY\", \"quantity\": 2}"

# 7. Riuso improprio della chiave con payload diverso -> 409 Conflict
curl -i -X POST http://localhost:8004/orders \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: ${IDEM_KEY}" \
  -d "{\"user_id\": \"${USER_ID}\", \"symbol\": \"AAPL\", \"side\": \"BUY\", \"quantity\": 9}"

# 8. Verifica portafoglio aggiornato e storico ordini
curl -s "http://localhost:8003/portfolios/${USER_ID}"
curl -s "http://localhost:8004/users/${USER_ID}/orders"

# 9. Soft Delete utente + freeze sincrono portafoglio
curl -s -X DELETE "http://localhost:8001/users/${USER_ID}"
curl -s "http://localhost:8003/portfolios/${USER_ID}"
```

---

## 7. Verifica degli Invarianti

Il sistema garantisce tre invarianti fondamentali, anche sotto richieste concorrenti e ripetute:
1. **Saldi non negativi:** `cash_scaled >= 0` e `quantity >= 0`, protetti da `SELECT ... FOR UPDATE` in `portfolio` e vincoli `CHECK` su PostgreSQL.
2. **Una sola applicazione per ordine:** garantita dalla `Idempotency-Key` su `orders`, dal *Forward Recovery* sugli ordini `PENDING` e dalla chiave primaria `applied_orders(order_id)` in `portfolio`.
3. **Conservazione del cash:** per ogni utente, `cash_scaled == 100000000 - sum(BUY eseguiti) + sum(SELL eseguiti)` senza errori di arrotondamento grazie alla scala esatta `10^-4 USD`.

Per verificare rapidamente la chiamata gRPC `ApplyOrder` dall'interno del container `orders` è disponibile lo script [scripts/check_apply_order.py](file:///c:/Users/anton/Documents/Università/Distribuited%20System%20and%20Big%20Data/ProgettoDSBD/scripts/check_apply_order.py). La suite automatica end-to-end completa per tutti gli scenari (`scripts/verify_invariants.py`) fa parte del passo di integrazione finale (WP5).
