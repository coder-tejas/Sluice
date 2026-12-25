from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException

from app.core.config import get_settings
from app.core.database_async import get_async_db
from app.core.internal_auth import InternalAuth
from app.core.metrics import METRICS
from app.schemas.artifact import (
    ArtifactDownload,
    ArtifactRead,
    ArtifactUploadComplete,
    ArtifactUploadCreate,
    ArtifactUploadRead,
)
from app.services.artifact import (
    ArtifactConflictError,
    ArtifactExpiredError,
    ArtifactNotFoundError,
    ArtifactNotReadyError,
    ArtifactQuotaError,
    ArtifactService,
    ArtifactTooLargeError,
)
from app.services.artifact_store import ArtifactStoreError

router = APIRouter(prefix="/artifacts", tags=["Artifacts"])
DbSession = Annotated[AsyncSession, Depends(get_async_db)]


def get_artifact_service(request: Request, db: DbSession) -> ArtifactService:
    return ArtifactService(
        db,
        request.app.state.artifact_store,
        get_settings(),
        METRICS,
    )


Service = Annotated[ArtifactService, Depends(get_artifact_service)]


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ArtifactNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ArtifactExpiredError):
        return HTTPException(status_code=410, detail=str(exc))
    if isinstance(exc, ArtifactQuotaError):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, ArtifactTooLargeError):
        return HTTPException(status_code=413, detail=str(exc))
    if isinstance(exc, (ArtifactConflictError, ArtifactNotReadyError)):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ArtifactStoreError):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


@router.post(
    "/uploads",
    summary="Create a scoped artifact upload session",
    status_code=201,
    response_model=ArtifactUploadRead,
)
async def create_upload(data: ArtifactUploadCreate, service: Service):
    try:
        return await service.create_upload(data)
    except Exception as exc:
        raise _map_error(exc) from exc


@router.post(
    "/uploads/{upload_id}/complete",
    summary="Complete and verify an artifact upload (idempotent)",
    response_model=ArtifactRead,
)
async def complete_upload(
    upload_id: str, data: ArtifactUploadComplete, service: Service
):
    try:
        return await service.complete_upload(upload_id, data.parts)
    except Exception as exc:
        raise _map_error(exc) from exc


@router.delete("/uploads/{upload_id}", status_code=204)
async def abort_upload(upload_id: str, service: Service):
    try:
        await service.abort_upload(upload_id)
    except Exception as exc:
        raise _map_error(exc) from exc
    return Response(status_code=204)


@router.get("", summary="List artifacts", response_model=list[ArtifactRead])
async def list_artifacts(
    service: Service,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: str | None = None,
    kind: str | None = None,
    artifact_format: str | None = None,
):
    return await service.list(
        limit,
        offset,
        status=status,
        kind=kind,
        artifact_format=artifact_format,
    )


@router.get("/{artifact_id}", response_model=ArtifactRead)
async def get_artifact(artifact_id: int, service: Service):
    try:
        return await service.get(artifact_id)
    except Exception as exc:
        raise _map_error(exc) from exc


@router.get(
    "/{artifact_id}/worker-download",
    summary="Get internal download manifest for an inference worker (internal)",
    response_model=ArtifactDownload,
)
async def worker_download_artifact(artifact_id: int, service: Service, _: InternalAuth):
    try:
        return await service.worker_download(artifact_id)
    except Exception as exc:
        raise _map_error(exc) from exc


@router.get(
    "/{artifact_id}/download",
    summary="Get short-lived download authorization",
    response_model=ArtifactDownload,
)
async def download_artifact(artifact_id: int, service: Service):
    try:
        return await service.download(artifact_id)
    except Exception as exc:
        raise _map_error(exc) from exc


@router.delete(
    "/{artifact_id}",
    summary="Delete an unreferenced artifact and its objects",
    status_code=204,
)
async def delete_artifact(artifact_id: int, service: Service):
    try:
        await service.delete(artifact_id)
    except Exception as exc:
        raise _map_error(exc) from exc
    return Response(status_code=204)
