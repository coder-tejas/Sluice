from fastapi import APIRouter

from app.api.v1.api_keys import router as api_keys_router
from app.api.v1.artifacts import router as artifacts_router
from app.api.v1.db import router as db_router
from app.api.v1.deployments import router as deployments_router
from app.api.v1.health import router as health_router
from app.api.v1.metadata import router as metadata_router
from app.api.v1.models import router as models_router
from app.api.v1.routing import router as routing_router
from app.api.v1.runtimes import router as runtimes_router
from app.api.v1.usage import router as usage_router

router = APIRouter(prefix="/v1")
router.include_router(health_router)
router.include_router(db_router)
router.include_router(metadata_router)
router.include_router(api_keys_router)
router.include_router(artifacts_router)
router.include_router(models_router)
router.include_router(deployments_router)
router.include_router(usage_router)
router.include_router(routing_router)
router.include_router(runtimes_router)
