"""Configurazione logging JSON strutturato su stdout per i 4 microservizi."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from .context import get_request_id


class JsonLogFormatter(logging.Formatter):
    """Formatter che emette un oggetto JSON per riga conforme allo standard WP0."""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "service": getattr(record, "service", self.service_name),
            "request_id": getattr(record, "request_id", None) or get_request_id(),
            "operation": getattr(record, "operation", record.name),
            "status": getattr(record, "status", "OK"),
            "duration_ms": round(float(getattr(record, "duration_ms", 0.0)), 3),
            "message": record.getMessage(),
        }

        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            for key, value in extra_fields.items():
                if key not in payload:
                    payload[key] = value

        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str, ensure_ascii=True)


def configure_logging(service_name: str, level: str = "INFO") -> logging.Logger:
    """Configura il logger root su stdout con JsonLogFormatter."""
    resolved_level = getattr(logging, level.upper(), logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter(service_name=service_name))

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(resolved_level)

    for noisy_logger in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(noisy_logger).setLevel(resolved_level)

    service_logger = logging.getLogger(service_name)
    service_logger.setLevel(resolved_level)
    return service_logger


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    *,
    operation: str,
    status: str | int,
    duration_ms: float = 0.0,
    extra_fields: dict[str, Any] | None = None,
    exc_info: Any = None,
) -> None:
    """Emette un evento strutturato con tutti i campi standard WP0."""
    logger.log(
        level,
        message,
        extra={
            "operation": operation,
            "status": status,
            "duration_ms": duration_ms,
            "request_id": get_request_id(),
            "extra_fields": extra_fields or {},
        },
        exc_info=exc_info,
    )
