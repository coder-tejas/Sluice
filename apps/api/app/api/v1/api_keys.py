from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException

from app.core.database_async import get_async_db
from app.schemas.api_key import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyRead,
    VerifyRequest,
    VerifyResponse,
)
from app.services.api_key import ApiKeyNotFoundError, ApiKeyService

router = APIRouter(tags=["API keys"])


@router.post(
    "/api-keys",
    summary="Create an API key (raw key returned once)",
    status_code=201,
    response_model=ApiKeyCreated,
)
async def create_api_key(
    data: ApiKeyCreate,
    db: Annotated[AsyncSession, Depends(get_async_db)],
):
    return await ApiKeyService(db).create_key(data)


@router.get(
    "/api-keys",
    summary="List API keys (metadata only)",
    response_model=list[ApiKeyRead],
)
async def list_api_keys(
    db: Annotated[AsyncSession, Depends(get_async_db)],
    limit: int = 100,
    offset: int = 0,
):
    return await ApiKeyService(db).list_keys(limit, offset)


@router.delete(
    "/api-keys/{key_id}",
    summary="Revoke an API key",
    status_code=204,
)
async def revoke_api_key(
    key_id: int,
    db: Annotated[AsyncSession, Depends(get_async_db)],
):
    try:
        await ApiKeyService(db).revoke_key(key_id)
    except ApiKeyNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post(
    "/auth/verify",
    summary="Verify an API key (internal)",
    response_model=VerifyResponse,
)
async def verify_api_key(
    data: VerifyRequest,
    db: Annotated[AsyncSession, Depends(get_async_db)],
):
    entry = await ApiKeyService(db).verify_key(data.key)
    if entry is None:
        return VerifyResponse(valid=False)
    return VerifyResponse(valid=True, key_id=entry.id, key_prefix=entry.key_prefix)
