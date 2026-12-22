import secrets
from datetime import datetime
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException

from app.core.config import get_settings
from app.core.database_async import get_async_db
from app.core.metrics import METRICS
from app.repositories.usage import UsageFilters
from app.schemas.usage import (
    Outcome,
    UsageEventIn,
    UsageRecordRead,
    UsageStatus,
    UsageSummary,
)
from app.services.usage import UsageConflictError, UsageService, UsageValidationError

router = APIRouter(prefix="/usage", tags=["Usage"])

DbSession = Annotated[AsyncSession, Depends(get_async_db)]


def require_internal_token(
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    """Usage ingestion is internal: router → control plane only."""
    expected = get_settings().internal_token
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="usage ingestion is disabled; set SLUICE_INTERNAL_TOKEN",
        )
    if not secrets.compare_digest(x_internal_token or "", expected):
        raise HTTPException(status_code=401, detail="invalid internal token")


InternalAuth = Annotated[None, Depends(require_internal_token)]


def _filters(
    start: datetime | None,
    end: datetime | None,
    model: str | None,
    deployment_id: int | None,
    api_key_id: int | None,
    model_version_id: int | None,
    outcome: Outcome | None,
    usage_status: UsageStatus | None,
) -> UsageFilters:
    return UsageFilters(
        start=start,
        end=end,
        model=model,
        deployment_id=deployment_id,
        api_key_id=api_key_id,
        model_version_id=model_version_id,
        outcome=outcome,
        usage_status=usage_status,
    )


@router.post(
    "/events",
    summary="Record one inference usage event (internal)",
    status_code=201,
)
async def ingest_usage_event(
    data: UsageEventIn,
    response: Response,
    db: DbSession,
    _: InternalAuth,
):
    METRICS.usage_received.inc()
    started = monotonic()
    try:
        with METRICS.db_operation("usage_ingest"):
            result = await UsageService(db).ingest(data)
    except UsageConflictError as e:
        METRICS.usage_conflict.inc()
        raise HTTPException(status_code=409, detail=str(e))
    except Exception:
        METRICS.usage_persistence_errors.inc()
        raise
    finally:
        METRICS.usage_ingestion_duration.observe(monotonic() - started)
    if result.duplicate:
        METRICS.usage_duplicate.inc()
        response.status_code = 200
    else:
        METRICS.usage_persisted.inc()
    return result


@router.get(
    "/records",
    summary="List usage records",
    response_model=list[UsageRecordRead],
)
async def list_usage_records(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    start: datetime | None = None,
    end: datetime | None = None,
    model: str | None = None,
    deployment_id: Annotated[int | None, Query(gt=0)] = None,
    api_key_id: Annotated[int | None, Query(gt=0)] = None,
    model_version_id: Annotated[int | None, Query(gt=0)] = None,
    outcome: Outcome | None = None,
    usage_status: UsageStatus | None = None,
):
    filters = _filters(
        start,
        end,
        model,
        deployment_id,
        api_key_id,
        model_version_id,
        outcome,
        usage_status,
    )
    try:
        return await UsageService(db).list(filters, limit, offset)
    except UsageValidationError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get(
    "/summary",
    summary="Aggregate usage over a time range",
    response_model=UsageSummary,
)
async def summarize_usage(
    db: DbSession,
    start: datetime | None = None,
    end: datetime | None = None,
    model: str | None = None,
    deployment_id: Annotated[int | None, Query(gt=0)] = None,
    api_key_id: Annotated[int | None, Query(gt=0)] = None,
    model_version_id: Annotated[int | None, Query(gt=0)] = None,
    outcome: Outcome | None = None,
    usage_status: UsageStatus | None = None,
):
    filters = _filters(
        start,
        end,
        model,
        deployment_id,
        api_key_id,
        model_version_id,
        outcome,
        usage_status,
    )
    try:
        return await UsageService(db).summary(filters)
    except UsageValidationError as e:
        raise HTTPException(status_code=422, detail=str(e))
