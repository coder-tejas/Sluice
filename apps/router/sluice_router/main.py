import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

import httpx
import structlog
from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from starlette.exceptions import HTTPException

from sluice_router.accounting import (
    AccountingSink,
    HttpAccountingSink,
    NullAccountingSink,
    UsageEvent,
)
from sluice_router.auth import (
    AuthUnavailableError,
    ControlPlaneVerifier,
    KeyInfo,
    KeyVerifier,
)
from sluice_router.config import get_settings
from sluice_router.errors import (
    OpenAIError,
    http_error_handler,
    openai_error_handler,
    upstream_response,
    validation_error_handler,
)
from sluice_router.metrics import (
    UPSTREAM_ENDPOINT,
    InferenceTracker,
    RouterMetrics,
    RouterMetricsMiddleware,
)
from sluice_router.sse import SseUsageExtractor, StreamUsage, parse_usage

AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}
logger = structlog.get_logger("sluice_router")


def unauthorized(message: str) -> OpenAIError:
    return OpenAIError(
        401,
        message,
        type_="authentication_error",
        code="invalid_api_key",
        headers=AUTH_HEADERS,
    )


async def require_key(
    request: Request,
    authorization: str | None = Header(default=None),
) -> KeyInfo:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthorized("You must provide an API key in the Authorization header.")
    key = token.strip()

    verifier: KeyVerifier = request.app.state.verifier
    try:
        info = await verifier.verify(key)
    except AuthUnavailableError:
        raise OpenAIError(
            503,
            "Authorization service is unavailable.",
            type_="server_error",
            code="auth_service_unavailable",
        )
    if info is None:
        raise unauthorized("Incorrect API key provided.")

    request.state.key_id = info.key_id
    request.state.key_prefix = info.key_prefix
    return info


def build_accounting(settings, metrics: RouterMetrics) -> AccountingSink:
    if not settings.internal_token:
        logger.warning("accounting_disabled", reason="SLUICE_INTERNAL_TOKEN is not set")
        return NullAccountingSink()
    return HttpAccountingSink(
        base_url=settings.control_plane_url,
        token=settings.internal_token,
        queue_size=settings.accounting_queue_size,
        max_attempts=settings.accounting_max_attempts,
        shutdown_timeout=settings.accounting_shutdown_timeout,
        metrics=metrics,
    )


def _usage_from_content(content: bytes) -> StreamUsage | None:
    try:
        payload = json.loads(content)
    except ValueError:
        return None
    return parse_usage(payload)


def create_app(
    upstream_transport: httpx.AsyncBaseTransport | None = None,
    verifier: KeyVerifier | None = None,
    accounting: AccountingSink | None = None,
    metrics: RouterMetrics | None = None,
) -> FastAPI:
    settings = get_settings()
    router_metrics = metrics or RouterMetrics()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.http = httpx.AsyncClient(
            base_url=settings.worker_url.rstrip("/"),
            timeout=httpx.Timeout(settings.upstream_timeout, connect=10.0),
            transport=upstream_transport,
        )
        app.state.verifier = verifier or ControlPlaneVerifier(
            base_url=settings.control_plane_url,
            ttl=settings.auth_cache_ttl,
            timeout=settings.auth_timeout,
        )
        app.state.metrics = router_metrics
        app.state.accounting = accounting or build_accounting(settings, router_metrics)
        router_metrics.bind_accounting_queue(app.state.accounting)
        await app.state.accounting.start()
        app.state.model_created = int(time.time())
        yield
        await app.state.accounting.aclose()
        await app.state.http.aclose()
        await app.state.verifier.aclose()

    app = FastAPI(title="Sluice Router", version="0.1.0", lifespan=lifespan)
    app.add_middleware(RouterMetricsMiddleware, metrics=router_metrics)
    app.add_exception_handler(OpenAIError, openai_error_handler)
    app.add_exception_handler(HTTPException, http_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics():
        return Response(
            router_metrics.render(), media_type=router_metrics.content_type()
        )

    @app.get("/v1/models")
    async def list_models(info: Annotated[KeyInfo, Depends(require_key)]):
        return {
            "object": "list",
            "data": [
                {
                    "id": settings.model_id,
                    "object": "model",
                    "created": app.state.model_created,
                    "owned_by": "sluice",
                }
            ],
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(
        request: Request, info: Annotated[KeyInfo, Depends(require_key)]
    ):
        tracker: InferenceTracker | None = None
        try:
            try:
                body = await request.json()
            except ValueError:
                raise OpenAIError(
                    400, "Request body must be valid JSON", code="invalid_json"
                )
            if not isinstance(body, dict):
                raise OpenAIError(
                    400, "Request body must be a JSON object", code="invalid_body"
                )
            if body.get("model") != settings.model_id:
                raise OpenAIError(
                    404,
                    f"The model '{body.get('model')}' does not exist",
                    param="model",
                    code="model_not_found",
                )
            if not isinstance(body.get("messages"), list) or not body["messages"]:
                raise OpenAIError(
                    400,
                    "You must provide a non-empty 'messages' array",
                    param="messages",
                    code="missing_messages",
                )

            client: httpx.AsyncClient = request.app.state.http
            accounting: AccountingSink = request.app.state.accounting
            streaming = bool(body.get("stream"))
            tracker = InferenceTracker(router_metrics, streaming)
            request_id = uuid4().hex
            started_at = datetime.now(UTC)
            started_monotonic = time.monotonic()
            emitted = False

            async def emit(
                outcome: str,
                status_code: int | None,
                usage: StreamUsage | None,
                usage_status: str | None = None,
            ) -> None:
                nonlocal emitted
                if emitted:
                    return
                emitted = True
                if usage_status is None:
                    usage_status = "complete" if usage is not None else "unavailable"
                event = UsageEvent(
                    request_id=request_id,
                    api_key_id=info.key_id,
                    requested_model=body["model"],
                    streaming=streaming,
                    outcome=outcome,
                    status_code=status_code,
                    started_at=started_at,
                    completed_at=datetime.now(UTC),
                    duration_ms=int((time.monotonic() - started_monotonic) * 1000),
                    usage_status=usage_status,
                    prompt_tokens=getattr(usage, "prompt_tokens", None),
                    completion_tokens=getattr(usage, "completion_tokens", None),
                    total_tokens=getattr(usage, "total_tokens", None),
                )
                try:
                    await accounting.record(event)
                except Exception:
                    logger.exception("usage_accounting_failed", request_id=request_id)

            def track_failure(outcome: str) -> None:
                tracker.finish(outcome, usage_status="unavailable")

            if not streaming:
                try:
                    with router_metrics.upstream():
                        upstream = await client.post("/v1/chat/completions", json=body)
                except asyncio.CancelledError:
                    await emit("client_disconnect", None, None)
                    track_failure("client_disconnect")
                    raise
                except httpx.TimeoutException as exc:
                    router_metrics.upstream_timeouts.labels(
                        endpoint=UPSTREAM_ENDPOINT
                    ).inc()
                    await emit("timeout", None, None)
                    track_failure("timeout")
                    raise OpenAIError(
                        502,
                        f"Upstream model server unavailable: {exc}",
                        type_="server_error",
                        code="upstream_unavailable",
                    )
                except httpx.HTTPError as exc:
                    router_metrics.upstream_errors.labels(
                        endpoint=UPSTREAM_ENDPOINT, reason="transport"
                    ).inc()
                    await emit("upstream_error", None, None)
                    track_failure("upstream_error")
                    raise OpenAIError(
                        502,
                        f"Upstream model server unavailable: {exc}",
                        type_="server_error",
                        code="upstream_unavailable",
                    )
                except Exception:
                    router_metrics.upstream_errors.labels(
                        endpoint=UPSTREAM_ENDPOINT, reason="internal"
                    ).inc()
                    await emit("internal_error", None, None)
                    track_failure("internal_error")
                    raise

                usage = (
                    _usage_from_content(upstream.content)
                    if upstream.status_code == 200
                    else None
                )
                outcome = "success" if upstream.status_code == 200 else "upstream_error"
                if upstream.status_code != 200:
                    router_metrics.upstream_errors.labels(
                        endpoint=UPSTREAM_ENDPOINT, reason="http_status"
                    ).inc()
                await emit(outcome, upstream.status_code, usage)
                tracker.finish(outcome, usage=usage)
                return upstream_response(upstream.status_code, upstream.content)

            client_requested_usage = bool(
                isinstance(body.get("stream_options"), dict)
                and body["stream_options"].get("include_usage")
            )
            upstream_body = body
            if not client_requested_usage:
                options = body.get("stream_options")
                options = dict(options) if isinstance(options, dict) else {}
                options["include_usage"] = True
                upstream_body = {**body, "stream_options": options}

            req = client.build_request(
                "POST",
                "/v1/chat/completions",
                json=upstream_body,
                headers={"accept": "text/event-stream"},
            )
            try:
                with router_metrics.upstream():
                    upstream = await client.send(req, stream=True)
            except asyncio.CancelledError:
                await emit("client_disconnect", None, None)
                track_failure("client_disconnect")
                raise
            except httpx.TimeoutException as exc:
                router_metrics.upstream_timeouts.labels(
                    endpoint=UPSTREAM_ENDPOINT
                ).inc()
                await emit("timeout", None, None)
                track_failure("timeout")
                raise OpenAIError(
                    502,
                    f"Upstream model server unavailable: {exc}",
                    type_="server_error",
                    code="upstream_unavailable",
                )
            except httpx.HTTPError as exc:
                router_metrics.upstream_errors.labels(
                    endpoint=UPSTREAM_ENDPOINT, reason="transport"
                ).inc()
                await emit("upstream_error", None, None)
                track_failure("upstream_error")
                raise OpenAIError(
                    502,
                    f"Upstream model server unavailable: {exc}",
                    type_="server_error",
                    code="upstream_unavailable",
                )
            except Exception:
                router_metrics.upstream_errors.labels(
                    endpoint=UPSTREAM_ENDPOINT, reason="internal"
                ).inc()
                await emit("internal_error", None, None)
                track_failure("internal_error")
                raise

            if upstream.status_code != 200:
                try:
                    raw = await upstream.aread()
                finally:
                    await upstream.aclose()
                router_metrics.upstream_errors.labels(
                    endpoint=UPSTREAM_ENDPOINT, reason="http_status"
                ).inc()
                await emit("upstream_error", upstream.status_code, None)
                tracker.finish("upstream_error", usage_status="unavailable")
                return upstream_response(upstream.status_code, raw)

            extractor = SseUsageExtractor(
                drop_internal_usage=not client_requested_usage
            )
            ttft: float | None = None

            async def relay():
                outcome = "success"
                nonlocal ttft
                try:
                    async for chunk in upstream.aiter_raw():
                        for event in extractor.feed(chunk):
                            if ttft is None and extractor.first_content_seen:
                                ttft = tracker.elapsed
                            yield event
                    trailing = extractor.flush()
                    if trailing:
                        yield trailing
                    if not extractor.saw_done:
                        outcome = "upstream_error"
                except (asyncio.CancelledError, GeneratorExit):
                    outcome = "client_disconnect"
                    raise
                except httpx.HTTPError:
                    router_metrics.upstream_errors.labels(
                        endpoint=UPSTREAM_ENDPOINT, reason="stream"
                    ).inc()
                    outcome = "upstream_error"
                except Exception:
                    router_metrics.upstream_errors.labels(
                        endpoint=UPSTREAM_ENDPOINT, reason="internal"
                    ).inc()
                    outcome = "internal_error"
                    raise
                finally:
                    try:
                        await upstream.aclose()
                    except Exception:
                        logger.exception("upstream_close_failed", request_id=request_id)
                    if extractor.usage is not None:
                        usage_status = "complete"
                    elif outcome == "success" and extractor.saw_done:
                        usage_status = "unavailable"
                    else:
                        usage_status = "incomplete"
                    await emit(outcome, 200, extractor.usage, usage_status)
                    tracker.finish(
                        outcome,
                        usage=extractor.usage,
                        usage_status=usage_status,
                        ttft=ttft,
                    )

            return StreamingResponse(
                relay(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        except OpenAIError:
            if tracker is not None:
                tracker.finish("internal_error", usage_status="unavailable")
            raise
        except asyncio.CancelledError:
            if tracker is not None:
                tracker.finish("client_disconnect", usage_status="unavailable")
            raise
        except Exception:
            if tracker is not None:
                tracker.finish("internal_error", usage_status="unavailable")
            raise

    return app


app = create_app()
