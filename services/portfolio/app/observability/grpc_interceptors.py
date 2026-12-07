"""Interceptor gRPC client e server per propagazione di x-request-id."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Iterable, Sequence

import grpc

from .context import (
    GRPC_REQUEST_ID_METADATA_KEY,
    ensure_request_id,
    generate_request_id,
    reset_request_id,
    set_request_id,
)
from .logging_config import log_event


def outgoing_grpc_metadata(
    extra: Sequence[tuple[str, str]] | None = None,
) -> tuple[tuple[str, str], ...]:
    """Restituisce metadata gRPC con x-request-id in minuscolo (vincolo HTTP/2)."""
    items = list(extra or ())
    has_request_id = any(k.lower() == GRPC_REQUEST_ID_METADATA_KEY for k, _ in items)
    if not has_request_id:
        items.append((GRPC_REQUEST_ID_METADATA_KEY, ensure_request_id()))
    return tuple(items)


class RequestIdServerInterceptor(grpc.ServerInterceptor):
    """Estrae x-request-id dai metadata in ingresso, imposta il ContextVar e logga."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger("grpc.server")

    def intercept_service(
        self,
        continuation: Callable[[grpc.HandlerCallDetails], Any],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> Any:
        handler = continuation(handler_call_details)
        if handler is None or handler.unary_unary is None:
            return handler

        method = handler_call_details.method or "unknown"
        request_id = _extract_grpc_request_id(handler_call_details.invocation_metadata)
        inner_unary_unary = handler.unary_unary

        def wrapped_unary_unary(request: Any, context: grpc.ServicerContext) -> Any:
            resolved_id = request_id or generate_request_id()
            token = set_request_id(resolved_id)
            start = time.monotonic()
            context.set_trailing_metadata(((GRPC_REQUEST_ID_METADATA_KEY, resolved_id),))
            try:
                response = inner_unary_unary(request, context)
                duration_ms = (time.monotonic() - start) * 1000.0
                log_event(
                    self.logger,
                    logging.INFO,
                    "Chiamata gRPC completata",
                    operation=method,
                    status="OK",
                    duration_ms=duration_ms,
                )
                return response
            except grpc.RpcError as exc:
                duration_ms = (time.monotonic() - start) * 1000.0
                code = exc.code().name if hasattr(exc, "code") else "ERROR"
                log_event(
                    self.logger,
                    logging.WARNING,
                    "Chiamata gRPC terminata con RpcError",
                    operation=method,
                    status=code,
                    duration_ms=duration_ms,
                )
                raise
            except Exception:
                duration_ms = (time.monotonic() - start) * 1000.0
                log_event(
                    self.logger,
                    logging.ERROR,
                    "Errore interno nel server gRPC",
                    operation=method,
                    status="INTERNAL",
                    duration_ms=duration_ms,
                    exc_info=True,
                )
                raise
            finally:
                reset_request_id(token)

        return grpc.unary_unary_rpc_method_handler(
            wrapped_unary_unary,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )


class RequestIdClientInterceptor(grpc.UnaryUnaryClientInterceptor):
    """Propaga x-request-id in minuscolo nelle chiamate gRPC client (orders -> portfolio)."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger("grpc.client")

    def intercept_unary_unary(
        self,
        continuation: Callable[[grpc.ClientCallDetails, Any], Any],
        client_call_details: grpc.ClientCallDetails,
        request: Any,
    ) -> Any:
        metadata = outgoing_grpc_metadata(client_call_details.metadata)
        updated_details = _ClientCallDetails(
            method=client_call_details.method,
            timeout=client_call_details.timeout,
            metadata=metadata,
            credentials=client_call_details.credentials,
            wait_for_ready=client_call_details.wait_for_ready,
            compression=client_call_details.compression,
        )
        start = time.monotonic()
        try:
            call_future = continuation(updated_details, request)
            duration_ms = (time.monotonic() - start) * 1000.0
            status = "OK"
            if hasattr(call_future, "code"):
                code_val = call_future.code()
                if code_val is not None:
                    status = code_val.name
            log_event(
                self.logger,
                logging.INFO,
                "Chiamata gRPC client eseguita",
                operation=str(client_call_details.method),
                status=status,
                duration_ms=duration_ms,
            )
            return call_future
        except grpc.RpcError as exc:
            duration_ms = (time.monotonic() - start) * 1000.0
            code = exc.code().name if hasattr(exc, "code") else "ERROR"
            log_event(
                self.logger,
                logging.WARNING,
                "Chiamata gRPC client fallita",
                operation=str(client_call_details.method),
                status=code,
                duration_ms=duration_ms,
            )
            raise


class _ClientCallDetails(grpc.ClientCallDetails):
    """Implementazione concreta di grpc.ClientCallDetails per arricchire i metadata."""

    def __init__(
        self,
        *,
        method: str,
        timeout: float | None,
        metadata: Sequence[tuple[str, str]] | None,
        credentials: grpc.CallCredentials | None,
        wait_for_ready: bool | None,
        compression: grpc.Compression | None,
    ) -> None:
        self.method = method
        self.timeout = timeout
        self.metadata = metadata
        self.credentials = credentials
        self.wait_for_ready = wait_for_ready
        self.compression = compression


def _extract_grpc_request_id(
    metadata: Iterable[tuple[str, str | bytes]] | None,
) -> str | None:
    if not metadata:
        return None
    for key, value in metadata:
        if key.lower() == GRPC_REQUEST_ID_METADATA_KEY:
            text = value.decode("utf-8") if isinstance(value, bytes) else str(value)
            cleaned = text.strip()
            if cleaned:
                return cleaned
    return None
