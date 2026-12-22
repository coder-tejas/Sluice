import structlog
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.status import (
    HTTP_422_UNPROCESSABLE_ENTITY,
    HTTP_500_INTERNAL_SERVER_ERROR,
)

from app.core.metrics import METRICS

logger = structlog.get_logger("sluice.errors")


async def http_exception_handler(
    request: Request,
    exc: HTTPException,
):
    request_id = getattr(request.state, "request_id", None)

    METRICS.errors.labels(type="server" if exc.status_code >= 500 else "client").inc()
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": "HTTP_ERROR",
                "message": str(exc.detail),
                "request_id": request_id,
            }
        },
    )


def _jsonable(value):
    """Pydantic errors carry ctx values (e.g. ValueError) that json can't encode."""
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    request_id = getattr(request.state, "request_id", None)
    METRICS.errors.labels(type="validation").inc()
    return JSONResponse(
        status_code=HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation Error",
                "request_id": request_id,
                "details": _jsonable(exc.errors()),
            }
        },
    )


async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    METRICS.errors.labels(type="unhandled").inc()
    logger.exception(
        "unhandled_exception",
        exception_type=type(exc).__name__,
    )
    return JSONResponse(
        status_code=HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred",
                "request_id": request_id,
            }
        },
    )
