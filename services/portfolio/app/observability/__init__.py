"""Template di osservabilita condiviso per i microservizi Python 3.12 (WP0)."""

from .context import (
    GRPC_REQUEST_ID_METADATA_KEY,
    HTTP_REQUEST_ID_HEADER,
    ensure_request_id,
    generate_request_id,
    get_request_id,
    request_id_var,
    reset_request_id,
    set_request_id,
)
from .http_middleware import RequestIdLoggingMiddleware, outgoing_http_headers
from .logging_config import JsonLogFormatter, configure_logging, log_event

__all__ = [
    "GRPC_REQUEST_ID_METADATA_KEY",
    "HTTP_REQUEST_ID_HEADER",
    "JsonLogFormatter",
    "RequestIdLoggingMiddleware",
    "configure_logging",
    "ensure_request_id",
    "generate_request_id",
    "get_request_id",
    "log_event",
    "outgoing_http_headers",
    "request_id_var",
    "reset_request_id",
    "set_request_id",
]
