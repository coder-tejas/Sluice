from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database_async import get_async_db
from app.core.internal_auth import InternalAuth
from app.schemas.routing import RoutingSnapshot
from app.services.routing import RoutingSnapshotService

router = APIRouter(prefix="/routing", tags=["Routing"])

DbSession = Annotated[AsyncSession, Depends(get_async_db)]


@router.get(
    "/snapshot",
    summary="Authoritative routing snapshot (internal)",
    response_model=RoutingSnapshot,
)
async def routing_snapshot(db: DbSession, _: InternalAuth):
    return await RoutingSnapshotService(db).build()
