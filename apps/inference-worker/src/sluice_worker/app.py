"""FastAPI control and data-plane surface for a managed inference worker."""

import secrets
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from sluice_worker.cache import ArtifactCache
from sluice_worker.config import WorkerSettings, get_settings
from sluice_worker.runtime import RuntimeManager, RuntimeManagerError


def create_app(
    settings: WorkerSettings | None = None,
    *,
    cache: ArtifactCache | None = None,
    manager: RuntimeManager | None = None,
    control_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    resolved = settings or get_settings()
    artifact_cache = cache or ArtifactCache(
        resolved.cache_dir,
        max_bytes=resolved.max_cache_bytes,
        min_free_bytes=resolved.min_free_bytes,
        download_timeout=resolved.download_timeout_seconds,
    )
    runtime_manager = manager or RuntimeManager(
        resolved,
        artifact_cache,
        control_transport=control_transport,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        artifact_cache.startup_recovery()
        try:
            yield
        finally:
            await runtime_manager.aclose()
            await artifact_cache.aclose()

    app = FastAPI(
        title="Sluice Inference Worker",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.cache = artifact_cache
    app.state.runtime = runtime_manager

    def require_internal(request: Request) -> None:
        expected = resolved.internal_token
        if not expected:
            raise RuntimeManagerError(
                "internal endpoint is disabled; set SLUICE_WORKER_INTERNAL_TOKEN",
                503,
            )
        supplied = request.headers.get("x-internal-token", "")
        if not secrets.compare_digest(supplied, expected):
            raise RuntimeManagerError("invalid internal token", 401)

    @app.exception_handler(RuntimeManagerError)
    async def runtime_error(_: Request, exc: RuntimeManagerError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.get("/health")
    async def health():
        healthy, payload = await runtime_manager.health()
        return JSONResponse(status_code=200 if healthy else 503, content=payload)

    @app.post("/internal/start")
    async def start(request: Request):
        require_internal(request)
        try:
            payload = await request.json()
        except ValueError as exc:
            raise RuntimeManagerError("request body must be JSON", 400) from exc
        return await runtime_manager.start(payload)

    @app.post("/internal/stop")
    async def stop(request: Request):
        require_internal(request)
        return await runtime_manager.stop()

    @app.api_route(
        "/v1/{path:path}",
        methods=["GET", "POST", "OPTIONS"],
        include_in_schema=False,
    )
    async def proxy(request: Request, path: str):
        upstream = await runtime_manager.proxy(
            request, f"/v1/{path}", request.url.query
        )
        headers = {
            key: value
            for key, value in upstream.headers.items()
            if key.lower()
            not in {
                "content-length",
                "content-encoding",
                "transfer-encoding",
                "connection",
            }
        }
        if upstream.headers.get("content-type", "").startswith("text/event-stream"):
            return StreamingResponse(
                upstream.aiter_raw(),
                status_code=upstream.status_code,
                headers=headers,
                background=BackgroundTask(upstream.aclose),
            )
        try:
            content = await upstream.aread()
        finally:
            await upstream.aclose()
        return Response(
            content=content,
            status_code=upstream.status_code,
            headers=headers,
        )

    return app
