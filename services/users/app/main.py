import uuid
from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from app import service
from app.client import PortfolioClientError
from app.db import get_db
from app.schemas import UserIn, UserOut
from app.service import ErrorCode, ServiceError

app = FastAPI(title="users")


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(data: UserIn, session: Session = Depends(get_db)):
    try:
        return service.register_user(session=session, email=data.email)
    except ServiceError as exc:
        if exc.code == ErrorCode.EMAIL_ALREADY_EXISTS:
            raise HTTPException(status_code=409, detail=exc.message)
        raise HTTPException(status_code=400, detail=exc.message)


@app.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: uuid.UUID, session: Session = Depends(get_db)):
    try:
        return service.fetch_user(session=session, user_id=user_id)
    except ServiceError:
        raise HTTPException(status_code=404, detail="user not found")


@app.delete("/users/{user_id}", response_model=UserOut)
async def delete_user(user_id: uuid.UUID, session: Session = Depends(get_db)):
    try:
        return await service.delete_user(session=session, user_id=user_id)
    except PortfolioClientError:
        raise HTTPException(status_code=503, detail="portfolio is not reachable")
    except ServiceError as exc:
        if exc.code == ErrorCode.USER_NOT_FOUND:
            raise HTTPException(status_code=404, detail=exc.message)
        raise HTTPException(status_code=409, detail=exc.message)