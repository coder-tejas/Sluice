from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException

from app.core.database_async import get_async_db
from app.schemas.model import (
    ModelCreate,
    ModelRead,
    ModelUpdate,
    ModelVersionCreate,
    ModelVersionRead,
)
from app.services.registry import (
    DuplicateModelError,
    DuplicateVersionError,
    ModelInUseError,
    ModelNotFoundError,
    RegistryService,
    VersionInUseError,
    VersionNotFoundError,
)

router = APIRouter(prefix="/models", tags=["Model registry"])

DbSession = Annotated[AsyncSession, Depends(get_async_db)]


@router.post(
    "",
    summary="Register a model",
    status_code=201,
    response_model=ModelRead,
)
async def create_model(data: ModelCreate, db: DbSession):
    try:
        return await RegistryService(db).create_model(data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except DuplicateModelError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get(
    "",
    summary="List registered models",
    response_model=list[ModelRead],
)
async def list_models(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return await RegistryService(db).list_models(limit, offset)


@router.get(
    "/{slug}",
    summary="Read a model by slug",
    response_model=ModelRead,
)
async def get_model(slug: str, db: DbSession):
    try:
        return await RegistryService(db).get_model(slug)
    except ModelNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.patch(
    "/{slug}",
    summary="Update a model's name or description",
    response_model=ModelRead,
)
async def update_model(slug: str, data: ModelUpdate, db: DbSession):
    try:
        return await RegistryService(db).update_model(slug, data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ModelNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete(
    "/{slug}",
    summary="Delete a model and its versions",
    status_code=204,
)
async def delete_model(slug: str, db: DbSession):
    try:
        await RegistryService(db).delete_model(slug)
    except ModelNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ModelInUseError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post(
    "/{slug}/versions",
    summary="Register an immutable model version",
    status_code=201,
    response_model=ModelVersionRead,
)
async def create_model_version(
    slug: str, data: ModelVersionCreate, db: DbSession
):
    try:
        return await RegistryService(db).create_version(slug, data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ModelNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except DuplicateVersionError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get(
    "/{slug}/versions",
    summary="List a model's versions",
    response_model=list[ModelVersionRead],
)
async def list_model_versions(
    slug: str,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    try:
        return await RegistryService(db).list_versions(slug, limit, offset)
    except ModelNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get(
    "/{slug}/versions/{version}",
    summary="Read one model version",
    response_model=ModelVersionRead,
)
async def get_model_version(slug: str, version: str, db: DbSession):
    try:
        return await RegistryService(db).get_version(slug, version)
    except (ModelNotFoundError, VersionNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete(
    "/{slug}/versions/{version}",
    summary="Delete a model version",
    status_code=204,
)
async def delete_model_version(slug: str, version: str, db: DbSession):
    try:
        await RegistryService(db).delete_version(slug, version)
    except (ModelNotFoundError, VersionNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e))
    except VersionInUseError as e:
        raise HTTPException(status_code=409, detail=str(e))
