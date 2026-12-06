"""Middleware ASGI puro per X-Request-ID e helper header HTTP in uscita."""

from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable

from .context import (
    HTTP_REQUEST_ID_HEADER,
    ensure_request_id,
    generate_request_id,
    reset_request_id,
    set_request_id,
)
from .logging_config import log_event

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_REQUEST_ID_HEADER_BYTES = HTTP_REQUEST_ID_HEADER.lower().encode("latin-1")


class RequestIdLoggingMiddleware:
    """Middleware ASGI che gestisce X-Request-ID e logga ogni richiesta HTTP."""

    def __init__(self, app: ASGIApp, logger: logging.Logger | None = None) -> None:
        self.app = app
        self.logger = logger or logging.getLogger("http")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming_request_id = _extract_header(scope.get("headers", []), _REQUEST_ID_HEADER_BYTES)
        request_id = incoming_request_id or generate_request_id()
        token = set_request_id(request_id)

        method = scope.get("method", "HTTP")
        path = scope.get("path", "/")
        operation = f"{method} {path}"
        status_code = 500
        start = time.monotonic()

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                headers = list(message.get("headers", []))
                headers = [
                    (k, v) for k, v in headers if k.lower() != _REQUEST_ID_HEADER_BYTES
                ]
                headers.append((_REQUEST_ID_HEADER_BYTES, request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
            duration_ms = (time.monotonic() - start) * 1000.0
            level = logging.WARNING if status_code >= 400 else logging.INFO
            log_event(
                self.logger,
                level,
                "Richiesta HTTP completata",
                operation=operation,
                status=status_code,
                duration_ms=duration_ms,
            )
        except Exception:
            duration_ms = (time.monotonic() - start) * 1000.0
            log_event(
                self.logger,
                logging.ERROR,
                "Errore non gestito nella richiesta HTTP",
                operation=operation,
                status=500,
                duration_ms=duration_ms,
                exc_info=True,
            )
            raise
        finally:
            reset_request_id(token)


def outgoing_http_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Costruisce gli header per chiamate httpx propagando X-Request-ID."""
    headers = dict(extra or {})
    headers.setdefault(HTTP_REQUEST_ID_HEADER, ensure_request_id())
    return headers


def _extract_header(headers: list[tuple[bytes, bytes]], target: bytes) -> str | None:
    for key, value in headers:
        if key.lower() == target:
            decoded = value.decode("latin-1").strip()
            if decoded:
                return decoded
    return None
