from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class ApiKeyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    key_prefix: str
    created_at: datetime
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyRead):
    """The raw key is returned once, at creation, and never again."""

    key: str


class VerifyRequest(BaseModel):
    # Key travels in the body, never a query string (URLs end up in logs).
    key: str = Field(min_length=1, max_length=256)


class VerifyResponse(BaseModel):
    valid: bool
    key_id: int | None = None
    key_prefix: str | None = None
