import asyncio
from dataclasses import dataclass
from datetime import date
from uuid import UUID

import grpc
import httpx

from app.config import (
    MARKET_DATA_URL,
    PORTFOLIO_GRPC_ADDR,
    REMOTE_TIMEOUT_SECONDS,
    RETRY_DELAY_SECONDS,
)
from app.observability import outgoing_http_headers
from app.observability.grpc_interceptors import RequestIdClientInterceptor
from app.proto import portfolio_pb2, portfolio_pb2_grpc


class MarketPriceNotFoundError(Exception):
    pass


class MarketDataUnavailableError(Exception):
    pass


class PortfolioUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class LatestPrice:
    symbol: str
    close_price_scaled: int
    price_date: date
    is_stale: bool


@dataclass(frozen=True)
class PortfolioApplyResult:
    status: str
    reason: str | None
    resulting_cash_scaled: int
    resulting_position_qty: int


async def get_latest_price(symbol: str) -> LatestPrice:
    url = f"{MARKET_DATA_URL}/prices/{symbol}/latest"
    headers = outgoing_http_headers()
    last_exc: Exception | None = None

    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=REMOTE_TIMEOUT_SECONDS) as http_client:
                response = await http_client.get(url, headers=headers)

            if response.status_code == 404:
                raise MarketPriceNotFoundError(f"No price available for symbol {symbol}")

            response.raise_for_status()
            payload = response.json()
            return LatestPrice(
                symbol=str(payload["symbol"]),
                close_price_scaled=int(payload["close_price_scaled"]),
                price_date=date.fromisoformat(payload["price_date"]),
                is_stale=bool(payload.get("is_stale", False)),
            )
        except MarketPriceNotFoundError:
            raise
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_exc = exc
            if attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            break
        except httpx.HTTPStatusError as exc:
            raise MarketDataUnavailableError(
                f"market-data returned HTTP {exc.response.status_code} for {symbol}"
            ) from exc

    raise MarketDataUnavailableError(
        f"market-data unreachable for {symbol}: {last_exc}"
    ) from last_exc


def _apply_order_grpc_once(request: portfolio_pb2.ApplyOrderRequest) -> PortfolioApplyResult:
    channel = grpc.insecure_channel(PORTFOLIO_GRPC_ADDR)
    intercepted_channel = grpc.intercept_channel(channel, RequestIdClientInterceptor())
    try:
        stub = portfolio_pb2_grpc.PortfolioServiceStub(intercepted_channel)
        response = stub.ApplyOrder(request, timeout=REMOTE_TIMEOUT_SECONDS)
    finally:
        channel.close()

    status = (
        "EXECUTED"
        if response.status == portfolio_pb2.EXECUTED
        else "REJECTED"
    )
    return PortfolioApplyResult(
        status=status,
        reason=response.reason or None,
        resulting_cash_scaled=int(response.resulting_cash_scaled),
        resulting_position_qty=int(response.resulting_position_qty),
    )


async def apply_order_in_portfolio(
    *,
    order_id: UUID,
    user_id: UUID,
    symbol: str,
    side: str,
    quantity: int,
    unit_price_scaled: int,
    price_date: date,
) -> PortfolioApplyResult:
    grpc_side = portfolio_pb2.BUY if side == "BUY" else portfolio_pb2.SELL
    request = portfolio_pb2.ApplyOrderRequest(
        order_id=str(order_id),
        user_id=str(user_id),
        symbol=symbol,
        side=grpc_side,
        quantity=quantity,
        unit_price_scaled=unit_price_scaled,
        price_date=price_date.isoformat(),
    )

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            return await asyncio.to_thread(_apply_order_grpc_once, request)
        except grpc.RpcError as exc:
            code = exc.code()
            if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                last_exc = exc
                if attempt == 0:
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
                    continue
                break
            raise PortfolioUnavailableError(
                f"portfolio gRPC error ({code.name}): {exc.details()}"
            ) from exc

    raise PortfolioUnavailableError(
        f"portfolio gRPC unreachable after retry: {last_exc}"
    ) from last_exc