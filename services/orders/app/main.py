import uuid
from fastapi import Depends, FastAPI, Header, HTTPException, status
from sqlalchemy.orm import Session

from app import service
from app.client import MarketDataUnavailableError, PortfolioUnavailableError
from app.config import LOG_LEVEL, SERVICE_NAME
from app.db import get_session
from app.observability import RequestIdLoggingMiddleware, configure_logging
from app.schemas import OrderIn, OrderOut
from app.service import (
    IdempotencyConflictError,
    OrderNotFoundError,
    OrderRejectedNoPriceError,
)

configure_logging(SERVICE_NAME, LOG_LEVEL)

app = FastAPI(title="orders")
app.add_middleware(RequestIdLoggingMiddleware)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(
    data: OrderIn,
    idempotency_key: uuid.UUID = Header(..., alias="Idempotency-Key"),
    session: Session = Depends(get_session),
):
    try:
        return await service.place_order(
            session=session,
            idempotency_key=idempotency_key,
            order_in=data,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OrderRejectedNoPriceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (MarketDataUnavailableError, PortfolioUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/orders/{order_id}", response_model=OrderOut)
def get_order(
    order_id: uuid.UUID,
    session: Session = Depends(get_session),
):
    try:
        return service.fetch_order(session=session, order_id=order_id)
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/users/{user_id}/orders", response_model=list[OrderOut])
def list_user_orders(
    user_id: uuid.UUID,
    session: Session = Depends(get_session),
):
    return service.fetch_user_orders(session=session, user_id=user_id)