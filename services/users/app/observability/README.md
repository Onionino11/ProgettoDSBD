# Template Observability (WP0)

Questo modulo definisce lo standard comune per:
1. Propagazione di `X-Request-ID` sulle richieste HTTP (REST) e `x-request-id` (rigorosamente in minuscolo per HTTP/2) sui gRPC Metadata.
2. Log strutturati JSON su `stdout` con i campi obbligatori:
   `timestamp`, `level`, `service`, `request_id`, `operation`, `status`, `duration_ms`.

## Come usarlo nei servizi (WP1 - WP4)

Per evitare di trasformare il repository in un distributed monolith, durante WP1-WP4 copia questa cartella dentro il singolo servizio:

```text
templates/observability/  --->  services/<servizio>/app/observability/
```

Nei servizi che non usano `grpcio` (`users`, `market-data`), puoi omettere `grpc_interceptors.py` oppure lasciarlo non importato (non viene importato da `__init__.py`).

## Integrazione FastAPI + `httpx`

```python
import os
from fastapi import FastAPI
import httpx

from app.observability import (
    RequestIdLoggingMiddleware,
    configure_logging,
    outgoing_http_headers,
)

logger = configure_logging(
    service_name=os.getenv("SERVICE_NAME", "users"),
    level=os.getenv("LOG_LEVEL", "INFO"),
)

app = FastAPI()
app.add_middleware(RequestIdLoggingMiddleware, logger=logger)


async def call_portfolio_freeze(client: httpx.AsyncClient, url: str) -> httpx.Response:
    return await client.patch(url, headers=outgoing_http_headers())
```

## Integrazione gRPC (`orders` client e `portfolio` server)

```python
import grpc
from app.observability.grpc_interceptors import (
    RequestIdClientInterceptor,
    RequestIdServerInterceptor,
)

# Lato server (portfolio)
server = grpc.server(
    executor,
    interceptors=[RequestIdServerInterceptor(logger=logger)],
)

# Lato client (orders)
base_channel = grpc.insecure_channel("portfolio:50051")
channel = grpc.intercept_channel(
    base_channel,
    RequestIdClientInterceptor(logger=logger),
)
```
