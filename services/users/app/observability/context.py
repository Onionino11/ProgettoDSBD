"""Contesto request-scoped per la propagazione end-to-end del Request-ID."""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token

HTTP_REQUEST_ID_HEADER = "X-Request-ID"
GRPC_REQUEST_ID_METADATA_KEY = "x-request-id"

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def generate_request_id() -> str:
    """Genera un nuovo UUIDv4 come stringa canonica."""
    return str(uuid.uuid4())


def get_request_id() -> str:
    """Restituisce il request_id corrente o '-' se fuori da una richiesta."""
    return request_id_var.get()


def set_request_id(request_id: str | None) -> Token[str]:
    """Imposta il request_id nel ContextVar corrente (generando UUIDv4 se vuoto)."""
    cleaned = (request_id or "").strip()
    if not cleaned:
        cleaned = generate_request_id()
    return request_id_var.set(cleaned)


def reset_request_id(token: Token[str]) -> None:
    """Ripristina il ContextVar al valore precedente tramite token."""
    request_id_var.reset(token)


def ensure_request_id() -> str:
    """Restituisce il request_id corrente oppure ne genera e memorizza uno nuovo."""
    current = request_id_var.get()
    if not current or current == "-":
        current = generate_request_id()
        request_id_var.set(current)
    return current
