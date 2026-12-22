import asyncio
import json
import time
from collections.abc import Callable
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
from sluice_router.routing import (
    RETRYABLE_STATUS,
    HttpRoutingTable,
    RouteEntry,
    RouteLease,
    RoutingError,
    RoutingTable,
    StaleRoutingError,
    UnknownModelError,
)
from sluice_router.sse import SseUsageExtractor, StreamUsage, parse_usage

AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}
MAX_EMBEDDING_INPUTS = 2048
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


def build_routing(settings, metrics: RouterMetrics) -> RoutingTable:
    if not settings.internal_token:
        logger.warning("routing_disabled", reason="SLUICE_INTERNAL_TOKEN is not set")
    return HttpRoutingTable(
        base_url=settings.control_plane_url,
        token=settings.internal_token,
        refresh_interval=settings.routing_refresh_interval,
        timeout=settings.routing_refresh_timeout,
        max_age=settings.routing_max_age,
        cooldown=settings.routing_cooldown,
        metrics=metrics,
    )


def _usage_from_content(content: bytes) -> StreamUsage | None:
    try:
        payload = json.loads(content)
    except ValueError:
        return None
    return parse_usage(payload)


def _usage_from_embeddings(content: bytes) -> StreamUsage | None:
    try:
        payload = json.loads(content)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens")
    total = usage.get("total_tokens")
    completion = usage.get("completion_tokens", 0)
    for value in (prompt, total, completion):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return None
    if total != prompt + completion:
        return None
    return StreamUsage(prompt, completion, total)


def _routing_error(exc: RoutingError, model: str) -> OpenAIError:
    if isinstance(exc, UnknownModelError):
        return OpenAIError(
            404,
            f"The model '{model}' does not exist",
            param="model",
            code="model_not_found",
        )
    if isinstance(exc, StaleRoutingError):
        return OpenAIError(
            503,
            "Routing configuration is unavailable.",
            type_="server_error",
            code="routing_unavailable",
        )
    return OpenAIError(
        503,
        f"No worker is available for model '{model}'.",
        type_="server_error",
        code="model_unavailable",
    )


def create_app(
    upstream_transport: httpx.AsyncBaseTransport | None = None,
    verifier: KeyVerifier | None = None,
    accounting: AccountingSink | None = None,
    metrics: RouterMetrics | None = None,
    routing: RoutingTable | None = None,
) -> FastAPI:
    settings = get_settings()
    router_metrics = metrics or RouterMetrics()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.http = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.upstream_timeout, connect=10.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
            transport=upstream_transport,
        )
        app.state.verifier = verifier or ControlPlaneVerifier(
            base_url=settings.control_plane_url,
            ttl=settings.auth_cache_ttl,
            timeout=settings.auth_timeout,
        )
        app.state.metrics = router_metrics
        app.state.accounting = accounting or build_accounting(settings, router_metrics)
        app.state.routing = routing or build_routing(settings, router_metrics)
        router_metrics.bind_accounting_queue(app.state.accounting)
        router_metrics.bind_routing(app.state.routing)
        await app.state.accounting.start()
        await app.state.routing.start()
        app.state.model_created = int(time.time())
        yield
        await app.state.routing.aclose()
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

    async def proxy_nonstream(
        request: Request,
        info: KeyInfo,
        body: dict,
        requested_model: str,
        operation: str,
        upstream_path: str,
        parse_upstream_usage: Callable[[bytes], StreamUsage | None],
    ) -> Response:
        client: httpx.AsyncClient = request.app.state.http
        accounting: AccountingSink = request.app.state.accounting
        routing: RoutingTable = request.app.state.routing
        request_id = uuid4().hex
        started_at = datetime.now(UTC)
        started_monotonic = time.monotonic()
        emitted = False

        try:
            lease = routing.acquire(requested_model, operation=operation)
        except RoutingError as exc:
            router_metrics.routing_requests.labels(outcome=exc.reason).inc()
            router_metrics.routing_selection_failures.labels(reason=exc.reason).inc()
            raise _routing_error(exc, requested_model)

        router_metrics.routing_requests.labels(outcome="selected").inc()
        attribution: RouteEntry = lease.entry
        tracker = InferenceTracker(router_metrics, False, operation)
        attempted: set[int] = {lease.entry.deployment_id}
        attempts = 1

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
                requested_model=requested_model,
                model_version_id=attribution.version_id,
                deployment_id=attribution.deployment_id,
                streaming=False,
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

        def payload_for(entry: RouteEntry) -> dict:
            if entry.upstream_name == requested_model:
                return body
            return {**body, "model": entry.upstream_name}

        def next_lease():
            nonlocal lease, attempts
            if attempts >= settings.routing_max_attempts:
                return None
            try:
                candidate = routing.acquire(
                    requested_model,
                    frozenset(attempted),
                    operation=operation,
                )
            except RoutingError:
                return None
            router_metrics.routing_retries.inc()
            attempted.add(candidate.entry.deployment_id)
            lease = candidate
            attempts += 1
            return candidate

        def retry_after(result: str) -> bool:
            router_metrics.routing_upstream_attempts.labels(result=result).inc()
            routing.mark_failure(lease.entry.deployment_id)
            lease.release()
            return next_lease() is not None

        while True:
            upstream_body = payload_for(lease.entry)
            try:
                with router_metrics.upstream():
                    upstream = await client.post(
                        f"{lease.entry.worker_endpoint}{upstream_path}",
                        json=upstream_body,
                    )
            except asyncio.CancelledError:
                attribution = lease.entry
                tracker.finish("client_disconnect", usage_status="unavailable")
                await emit("client_disconnect", None, None)
                lease.release()
                raise
            except httpx.TimeoutException as exc:
                router_metrics.upstream_timeouts.labels(
                    endpoint=UPSTREAM_ENDPOINT
                ).inc()
                if retry_after("timeout"):
                    continue
                attribution = lease.entry
                tracker.finish("timeout", usage_status="unavailable")
                await emit("timeout", None, None)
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
                if retry_after("transport"):
                    continue
                attribution = lease.entry
                tracker.finish("upstream_error", usage_status="unavailable")
                await emit("upstream_error", None, None)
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
                router_metrics.routing_upstream_attempts.labels(result="internal").inc()
                attribution = lease.entry
                tracker.finish("internal_error", usage_status="unavailable")
                await emit("internal_error", None, None)
                lease.release()
                raise

            if upstream.status_code == 200:
                router_metrics.routing_upstream_attempts.labels(result="success").inc()
                routing.mark_success(lease.entry.deployment_id)
                usage = parse_upstream_usage(upstream.content)
                attribution = lease.entry
                await emit("success", 200, usage)
                tracker.finish("success", usage=usage)
                lease.release()
                content = upstream.content
                try:
                    payload = json.loads(content)
                    if isinstance(payload, dict):
                        payload["model"] = requested_model
                        content = json.dumps(payload).encode()
                except (ValueError, TypeError):
                    pass
                return upstream_response(200, content)

            router_metrics.routing_upstream_attempts.labels(result="http_error").inc()
            if upstream.status_code in RETRYABLE_STATUS and retry_after(
                "retryable_status"
            ):
                continue
            if upstream.status_code >= 500:
                routing.mark_failure(lease.entry.deployment_id)
            router_metrics.upstream_errors.labels(
                endpoint=UPSTREAM_ENDPOINT, reason="http_status"
            ).inc()
            attribution = lease.entry
            await emit("upstream_error", upstream.status_code, None)
            tracker.finish("upstream_error", usage_status="unavailable")
            lease.release()
            return upstream_response(upstream.status_code, upstream.content)

    @app.get("/v1/models")
    async def list_models(info: Annotated[KeyInfo, Depends(require_key)]):
        try:
            ids = app.state.routing.route_ids()
        except StaleRoutingError:
            raise _routing_error(StaleRoutingError(), "")
        snapshot = app.state.routing.snapshot
        created = (
            int(snapshot.generated_at.timestamp()) if snapshot else int(time.time())
        )
        return {
            "object": "list",
            "data": [
                {
                    "id": model_id,
                    "object": "model",
                    "created": created,
                    "owned_by": "sluice",
                }
                for model_id in ids
            ],
        }

    @app.post("/v1/embeddings")
    async def embeddings(
        request: Request, info: Annotated[KeyInfo, Depends(require_key)]
    ):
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
        requested_model = body.get("model")
        if not isinstance(requested_model, str) or not requested_model:
            raise OpenAIError(
                404,
                f"The model '{requested_model}' does not exist",
                param="model",
                code="model_not_found",
            )
        if body.get("stream"):
            raise OpenAIError(
                400,
                "Streaming is not supported for embeddings",
                param="stream",
                code="unsupported_stream",
            )

        if "input" not in body:
            raise OpenAIError(
                400,
                "You must provide a non-empty 'input'",
                param="input",
                code="missing_input",
            )
        inputs = body["input"]
        if isinstance(inputs, str):
            if not inputs.strip():
                raise OpenAIError(
                    400,
                    "You must provide a non-empty 'input'",
                    param="input",
                    code="missing_input",
                )
        elif isinstance(inputs, list):
            if not inputs:
                raise OpenAIError(
                    400,
                    "You must provide a non-empty 'input'",
                    param="input",
                    code="missing_input",
                )
            if len(inputs) > MAX_EMBEDDING_INPUTS:
                raise OpenAIError(
                    400,
                    f"'input' supports at most {MAX_EMBEDDING_INPUTS} items",
                    param="input",
                    code="input_too_large",
                )
        else:
            raise OpenAIError(
                400,
                "'input' must be a string or an array",
                param="input",
                code="invalid_input",
            )

        return await proxy_nonstream(
            request,
            info,
            body,
            requested_model,
            "embeddings",
            "/v1/embeddings",
            _usage_from_embeddings,
        )

    @app.post("/v1/chat/completions")
    async def chat_completions(
        request: Request, info: Annotated[KeyInfo, Depends(require_key)]
    ):
        tracker: InferenceTracker | None = None
        attribution: RouteEntry | None = None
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
            requested_model = body.get("model")
            if not isinstance(requested_model, str) or not requested_model:
                raise OpenAIError(
                    404,
                    f"The model '{requested_model}' does not exist",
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

            if not body.get("stream"):
                return await proxy_nonstream(
                    request,
                    info,
                    body,
                    requested_model,
                    "chat",
                    "/v1/chat/completions",
                    _usage_from_content,
                )

            client: httpx.AsyncClient = request.app.state.http
            accounting: AccountingSink = request.app.state.accounting
            routing: RoutingTable = request.app.state.routing
            streaming = True
            request_id = uuid4().hex
            started_at = datetime.now(UTC)
            started_monotonic = time.monotonic()
            emitted = False

            client_requested_usage = bool(
                isinstance(body.get("stream_options"), dict)
                and body["stream_options"].get("include_usage")
            )
            base_body = body
            if streaming and not client_requested_usage:
                options = body.get("stream_options")
                options = dict(options) if isinstance(options, dict) else {}
                options["include_usage"] = True
                base_body = {**body, "stream_options": options}

            try:
                lease: RouteLease = routing.acquire(requested_model, operation="chat")
            except RoutingError as exc:
                router_metrics.routing_requests.labels(outcome=exc.reason).inc()
                router_metrics.routing_selection_failures.labels(
                    reason=exc.reason
                ).inc()
                raise _routing_error(exc, requested_model)

            router_metrics.routing_requests.labels(outcome="selected").inc()
            attribution = lease.entry
            tracker = InferenceTracker(router_metrics, streaming, "chat")
            attempted: set[int] = {lease.entry.deployment_id}
            attempts = 1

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
                    requested_model=requested_model,
                    model_version_id=(
                        attribution.version_id if attribution is not None else None
                    ),
                    deployment_id=(
                        attribution.deployment_id if attribution is not None else None
                    ),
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

            async def payload_for(entry: RouteEntry) -> dict:
                if entry.upstream_name == requested_model:
                    return base_body
                return {**base_body, "model": entry.upstream_name}

            def next_lease():
                nonlocal lease, attempts
                if attempts >= settings.routing_max_attempts:
                    return None
                try:
                    candidate = routing.acquire(
                        requested_model,
                        frozenset(attempted),
                        operation="chat",
                    )
                except RoutingError:
                    return None
                router_metrics.routing_retries.inc()
                attempted.add(candidate.entry.deployment_id)
                lease = candidate
                attempts += 1
                return candidate

            def retry_after(result: str) -> bool:
                router_metrics.routing_upstream_attempts.labels(result=result).inc()
                routing.mark_failure(lease.entry.deployment_id)
                lease.release()
                return next_lease() is not None

            while True:
                upstream_body = await payload_for(lease.entry)
                req = client.build_request(
                    "POST",
                    f"{lease.entry.worker_endpoint}/v1/chat/completions",
                    json=upstream_body,
                    headers={"accept": "text/event-stream"},
                )
                try:
                    with router_metrics.upstream():
                        upstream = await client.send(req, stream=True)
                except asyncio.CancelledError:
                    attribution = lease.entry
                    tracker.finish("client_disconnect", usage_status="unavailable")
                    await emit("client_disconnect", None, None)
                    lease.release()
                    raise
                except httpx.TimeoutException as exc:
                    router_metrics.upstream_timeouts.labels(
                        endpoint=UPSTREAM_ENDPOINT
                    ).inc()
                    if retry_after("timeout"):
                        continue
                    attribution = lease.entry
                    tracker.finish("timeout", usage_status="unavailable")
                    await emit("timeout", None, None)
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
                    if retry_after("transport"):
                        continue
                    attribution = lease.entry
                    tracker.finish("upstream_error", usage_status="unavailable")
                    await emit("upstream_error", None, None)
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
                    router_metrics.routing_upstream_attempts.labels(
                        result="internal"
                    ).inc()
                    attribution = lease.entry
                    tracker.finish("internal_error", usage_status="unavailable")
                    await emit("internal_error", None, None)
                    lease.release()
                    raise

                if upstream.status_code == 200:
                    router_metrics.routing_upstream_attempts.labels(
                        result="success"
                    ).inc()
                    routing.mark_success(lease.entry.deployment_id)
                    break

                router_metrics.routing_upstream_attempts.labels(
                    result="http_error"
                ).inc()
                if upstream.status_code in RETRYABLE_STATUS and retry_after(
                    "retryable_status"
                ):
                    continue
                try:
                    raw = await upstream.aread()
                finally:
                    await upstream.aclose()
                if upstream.status_code >= 500:
                    routing.mark_failure(lease.entry.deployment_id)
                router_metrics.upstream_errors.labels(
                    endpoint=UPSTREAM_ENDPOINT, reason="http_status"
                ).inc()
                attribution = lease.entry
                await emit("upstream_error", upstream.status_code, None)
                tracker.finish("upstream_error", usage_status="unavailable")
                lease.release()
                return upstream_response(upstream.status_code, raw)

            pinned = lease
            attribution = pinned.entry
            extractor = SseUsageExtractor(
                drop_internal_usage=not client_requested_usage,
                public_model=requested_model,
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
                    routing.mark_failure(pinned.entry.deployment_id)
                    outcome = "upstream_error"
                except Exception:
                    router_metrics.upstream_errors.labels(
                        endpoint=UPSTREAM_ENDPOINT, reason="internal"
                    ).inc()
                    routing.mark_failure(pinned.entry.deployment_id)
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
                    pinned.release()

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
