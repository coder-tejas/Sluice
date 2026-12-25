from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.core.database_async import (
    AsyncSessionLocal,
    async_engine,
    check_async_connection,
)
from app.core.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.logging import configure_logging
from app.core.metrics import METRICS
from app.core.metrics_middleware import MetricsMiddleware
from app.core.middleware import RequestIDMiddleware
from app.runtime import build_runtimes
from app.services.artifact import ArtifactService
from app.services.artifact_store import build_artifact_store
from app.services.deployment import DeploymentService

settings = get_settings()

configure_logging(
    log_level=settings.log_level,
    environment=settings.environment,
)

logger = structlog.get_logger("sluice")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info(
        "application_starting",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )
    try:
        assert await check_async_connection() == 1
    except Exception:
        logger.error("database_unreachable_at_startup")
        raise
    logger.info("database_connected")

    app.state.runtimes = build_runtimes(
        settings.worker_health_timeout,
        settings.internal_token,
        settings.runtime_start_timeout,
    )
    app.state.artifact_store = build_artifact_store(settings)
    try:
        async with AsyncSessionLocal() as session:
            recovered_artifacts = await ArtifactService(
                session, app.state.artifact_store, settings, METRICS
            ).recover_interrupted()
        if recovered_artifacts:
            logger.warning(
                "artifact_verifications_recovered", count=recovered_artifacts
            )
    except Exception:
        logger.exception("artifact_recovery_failed")
    # A transition that was in flight when the previous process died has no
    # adapter still working on it; fail it instead of leaving it half-started.
    try:
        async with AsyncSessionLocal() as session:
            recovered = await DeploymentService(
                session, app.state.runtimes
            ).recover_interrupted()
        if recovered:
            logger.warning("deployment_transitions_recovered", count=recovered)
    except Exception:
        logger.exception("deployment_recovery_failed")

    yield
    await app.state.runtimes.aclose()
    await app.state.artifact_store.aclose()
    await async_engine.dispose()
    logger.info("application_stopping")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=("Sluice is a prod grade-orientedML/LLM  inference platform"),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    RequestIDMiddleware,
)
app.add_middleware(
    MetricsMiddleware,
    metrics=METRICS,
)

app.add_exception_handler(
    HTTPException,
    http_exception_handler,
)

app.add_exception_handler(
    RequestValidationError,
    validation_exception_handler,
)

app.add_exception_handler(
    Exception,
    unhandled_exception_handler,
)

app.include_router(v1_router)


@app.get("/metrics", include_in_schema=False)
async def prometheus_metrics():
    return Response(
        METRICS.render(),
        media_type=METRICS.content_type(),
    )
