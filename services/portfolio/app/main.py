import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

import grpc
from fastapi import FastAPI, HTTPException
from sqlalchemy.exc import OperationalError

from . import service
from .client import UsersUnavailable
from .config import GRPC_PORT, LOG_LEVEL, SERVICE_NAME
from .observability import RequestIdLoggingMiddleware, configure_logging
from .observability.grpc_interceptors import RequestIdServerInterceptor
from .proto import portfolio_pb2 as pb
from .proto import portfolio_pb2_grpc as pbg
from .schemas import CreatePortfolioIn, PortfolioOut

logger = configure_logging(SERVICE_NAME, LOG_LEVEL)


class PortfolioServicer(pbg.PortfolioServiceServicer):
    def ApplyOrder(self, request, context):
        try:
            order_id = uuid.UUID(request.order_id)
            user_id = uuid.UUID(request.user_id)
        except ValueError:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "order_id/user_id non sono UUID")

        symbol = request.symbol
        if (symbol != symbol.strip().upper() or not 1 <= len(symbol) <= 16
                or request.quantity <= 0 or request.unit_price_scaled <= 0
                or request.side not in (pb.BUY, pb.SELL)):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "parametri ordine non validi")

        side = "BUY" if request.side == pb.BUY else "SELL"
        try:
            out = service.apply_order(order_id, user_id, symbol, side,
                                      request.quantity, request.unit_price_scaled)
        except OperationalError:
            context.abort(grpc.StatusCode.UNAVAILABLE, "database non raggiungibile")

        executed = out.status == "EXECUTED"
        return pb.ApplyOrderResponse(
            applied=executed,
            status=pb.EXECUTED if executed else pb.REJECTED,
            reason=out.reason,
            resulting_cash_scaled=out.cash_scaled,
            resulting_position_qty=out.position_qty,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    server = grpc.server(ThreadPoolExecutor(max_workers=10),   # = pool_size + max_overflow
                         interceptors=[RequestIdServerInterceptor(logger)])
    pbg.add_PortfolioServiceServicer_to_server(PortfolioServicer(), server)
    server.add_insecure_port(f"[::]:{GRPC_PORT}")
    server.start()
    logger.info("gRPC server avviato")
    yield
    server.stop(grace=5).wait()


app = FastAPI(title="portfolio", lifespan=lifespan)
app.add_middleware(RequestIdLoggingMiddleware, logger=logger)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/portfolios", response_model=PortfolioOut, status_code=201)
def create_portfolio(body: CreatePortfolioIn):
    try:
        return service.create_portfolio(body.user_id)
    except service.UserNotFound:
        raise HTTPException(404, "utente non trovato")
    except service.PortfolioExists:
        raise HTTPException(409, "portafoglio già esistente")
    except UsersUnavailable:
        raise HTTPException(503, "servizio users non disponibile")


@app.get("/portfolios/{user_id}", response_model=PortfolioOut)
def get_portfolio(user_id: uuid.UUID):
    try:
        return service.get_portfolio(user_id)
    except service.PortfolioNotFound:
        raise HTTPException(404, "portafoglio non trovato")


@app.patch("/portfolios/{user_id}/freeze", response_model=PortfolioOut)
def freeze(user_id: uuid.UUID):
    try:
        return service.freeze_portfolio(user_id)
    except service.PortfolioNotFound:
        raise HTTPException(404, "portafoglio non trovato")