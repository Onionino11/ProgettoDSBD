import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr


class UserIn(BaseModel):
    email: EmailStr


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    email: EmailStr
    status: str
    created_at: datetime
    deleted_at: datetime | None = None
    retention_expires_at: datetime | None = None