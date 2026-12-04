import uuid
from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from app import service
from app.client import PortfolioClientError
from app.config import LOG_LEVEL, SERVICE_NAME
from app.db import get_session
from app.observability import RequestIdLoggingMiddleware, configure_logging
from app.schemas import UserIn, UserOut
from app.service import (
    EmailAlreadyExistsError,
    UserAlreadyDeletedError,
    UserNotFoundError,
)

configure_logging(SERVICE_NAME, LOG_LEVEL)

app = FastAPI(title="users")
app.add_middleware(RequestIdLoggingMiddleware)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(data: UserIn, session: Session = Depends(get_session)):
    try:
        return service.register_user(session=session, email=data.email)
    except EmailAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: uuid.UUID, session: Session = Depends(get_session)):
    try:
        return service.fetch_user(session=session, user_id=user_id)
    except UserNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/users/{user_id}", response_model=UserOut)
async def delete_user(user_id: uuid.UUID, session: Session = Depends(get_session)):
    try:
        return await service.delete_user(session=session, user_id=user_id)
    except PortfolioClientError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except UserNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UserAlreadyDeletedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc