from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException

from app.core.database_async import get_async_db
from app.core.metrics import METRICS
from app.runtime import RuntimeRegistry
from app.schemas.deployment import (
    DeploymentCreate,
    DeploymentRead,
    DeploymentStatus,
    ObservedState,
)
from app.services.deployment import (
    DeploymentNotFoundError,
    DeploymentService,
    DeploymentVersionNotFoundError,
    DuplicateDeploymentError,
    InvalidTransitionError,
    RuntimeStartFailedError,
)

router = APIRouter(prefix="/deployments", tags=["Deployments"])

DbSession = Annotated[AsyncSession, Depends(get_async_db)]


def get_runtimes(request: Request) -> RuntimeRegistry:
    return request.app.state.runtimes


Runtimes = Annotated[RuntimeRegistry, Depends(get_runtimes)]


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


@router.post(
    "",
    summary="Create a deployment for a model version",
    status_code=201,
    response_model=DeploymentRead,
)
async def create_deployment(data: DeploymentCreate, db: DbSession, runtimes: Runtimes):
    try:
        return await DeploymentService(db, runtimes, METRICS).create(data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except (DeploymentVersionNotFoundError, DuplicateDeploymentError) as e:
        status_code = 409 if isinstance(e, DuplicateDeploymentError) else 404
        raise HTTPException(status_code=status_code, detail=str(e))


@router.get(
    "",
    summary="List deployments",
    response_model=list[DeploymentRead],
)
async def list_deployments(
    db: DbSession,
    runtimes: Runtimes,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    model_version_id: Annotated[int | None, Query(gt=0)] = None,
    observed_state: Annotated[ObservedState | None, Query()] = None,
):
    return await DeploymentService(db, runtimes, METRICS).list(
        limit, offset, model_version_id, observed_state
    )


@router.get(
    "/{deployment_id}",
    summary="Read a deployment",
    response_model=DeploymentRead,
)
async def get_deployment(deployment_id: int, db: DbSession, runtimes: Runtimes):
    try:
        return await DeploymentService(db, runtimes, METRICS).get(deployment_id)
    except DeploymentNotFoundError as e:
        raise _not_found(e)


@router.get(
    "/{deployment_id}/status",
    summary="Read deployment state and live worker health",
    response_model=DeploymentStatus,
)
async def get_deployment_status(deployment_id: int, db: DbSession, runtimes: Runtimes):
    try:
        return await DeploymentService(db, runtimes, METRICS).status(deployment_id)
    except DeploymentNotFoundError as e:
        raise _not_found(e)


@router.post(
    "/{deployment_id}/start",
    summary="Start a deployment (202 while a start is in progress)",
    response_model=DeploymentRead,
)
async def start_deployment(
    deployment_id: int,
    response: Response,
    db: DbSession,
    runtimes: Runtimes,
):
    try:
        result = await DeploymentService(db, runtimes, METRICS).start(deployment_id)
    except DeploymentNotFoundError as e:
        raise _not_found(e)
    except InvalidTransitionError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except RuntimeStartFailedError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if result.in_progress:
        response.status_code = 202
    return result.deployment


@router.post(
    "/{deployment_id}/stop",
    summary="Stop a deployment (202 while a stop is in progress)",
    response_model=DeploymentRead,
)
async def stop_deployment(
    deployment_id: int,
    response: Response,
    db: DbSession,
    runtimes: Runtimes,
):
    try:
        result = await DeploymentService(db, runtimes, METRICS).stop(deployment_id)
    except DeploymentNotFoundError as e:
        raise _not_found(e)
    except InvalidTransitionError as e:
        raise HTTPException(status_code=409, detail=str(e))
    if result.in_progress:
        response.status_code = 202
    return result.deployment


@router.delete(
    "/{deployment_id}",
    summary="Delete a stopped deployment",
    status_code=204,
)
async def delete_deployment(deployment_id: int, db: DbSession, runtimes: Runtimes):
    try:
        await DeploymentService(db, runtimes, METRICS).delete(deployment_id)
    except DeploymentNotFoundError as e:
        raise _not_found(e)
    except InvalidTransitionError as e:
        raise HTTPException(status_code=409, detail=str(e))
