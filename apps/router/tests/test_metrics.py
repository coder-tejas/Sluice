import asyncio
import json
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from prometheus_client.parser import text_string_to_metric_families

from sluice_router.accounting import HttpAccountingSink
from sluice_router.auth import KeyInfo, StaticVerifier
from sluice_router.main import create_app
from sluice_router.metrics import InferenceTracker, RouterMetrics
from tests.conftest import RecordingSink
from tests.routing_helpers import static_routing

TEST_KEY = "sk-sluice-testkey"
TEST_INFO = KeyInfo(key_id=7, key_prefix="sk-sluice-test")
HEADERS = {"Authorization": f"Bearer {TEST_KEY}"}
BODY = {
    "model": "qwen2.5-0.5b-instruct",
    "messages": [{"role": "user", "content": "hi"}],
    "max_tokens": 8,
}


def run(coro):
    return asyncio.run(coro)


def value(metrics: RouterMetrics, name: str, labels: dict | None = None):
    return metrics.registry.get_sample_value(name, labels or {})


def make_stub(
    *, delay: float = 0.0, gap: float = 0.0, usage: bool = True, fail: int | None = None
):
    stub = FastAPI()

    @stub.post("/v1/chat/completions")
    async def completions(request: Request):
        body = await request.json()
        if fail is not None:
            return JSONResponse(status_code=fail, content={"error": {"message": "x"}})
        if body.get("stream"):

            async def events():
                role = {"choices": [{"index": 0, "delta": {"role": "assistant"}}]}
                yield f"data: {json.dumps(role)}\n\n"
                await asyncio.sleep(delay)
                for token in ["Hel", "lo"]:
                    chunk = {"choices": [{"index": 0, "delta": {"content": token}}]}
                    yield f"data: {json.dumps(chunk)}\n\n"
                    if gap:
                        await asyncio.sleep(gap)
                if usage:
                    chunk = {
                        "choices": [],
                        "usage": {
                            "prompt_tokens": 4,
                            "completion_tokens": 2,
                            "total_tokens": 6,
                        },
                    }
                    yield f"data: {json.dumps(chunk)}\n\n"
                yield "data: [DONE]\n\n"

            return StreamingResponse(events(), media_type="text/event-stream")

        payload = {"choices": [{"message": {"role": "assistant", "content": "Hello!"}}]}
        if usage:
            payload["usage"] = {
                "prompt_tokens": 3,
                "completion_tokens": 2,
                "total_tokens": 5,
            }
        return payload

    return stub


@asynccontextmanager
async def _app(stub, metrics=None, sink=None):
    metrics = metrics or RouterMetrics()
    app = create_app(
        httpx.ASGITransport(app=stub),
        verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
        accounting=sink or RecordingSink(),
        metrics=metrics,
        routing=static_routing(),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://router"
        ) as http,
    ):
        yield http, metrics, app


def test_metrics_endpoint_is_valid_exposition():
    async def scenario():
        async with _app(make_stub()) as (http, _, _):
            await http.get("/v1/models", headers=HEADERS)
            return await http.get("/metrics")

    response = run(scenario())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    families = list(text_string_to_metric_families(response.text))
    names = {family.name for family in families}
    assert "sluice_router_http_requests" in names
    assert "sluice_inference_requests" in names
    assert "sluice_accounting_queue_depth" in names


def test_repeated_app_construction_does_not_duplicate_metrics():
    async def scenario():
        first = create_app(
            httpx.ASGITransport(app=make_stub()),
            verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
            accounting=RecordingSink(),
            routing=static_routing(),
        )
        second = create_app(
            httpx.ASGITransport(app=make_stub()),
            verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
            accounting=RecordingSink(),
            routing=static_routing(),
        )
        async with first.router.lifespan_context(first):
            pass
        async with second.router.lifespan_context(second):
            pass

    run(scenario())


def test_auth_failures_are_counted():
    async def scenario():
        async with _app(make_stub()) as (http, metrics, _):
            await http.get("/v1/models")
            return metrics

    metrics = run(scenario())

    assert (
        value(
            metrics,
            "sluice_router_http_requests_total",
            {"method": "GET", "route": "/v1/models", "status": "401"},
        )
        == 1
    )
    assert value(metrics, "sluice_router_http_requests_in_flight") == 0


def test_non_streaming_request_metrics():
    async def scenario():
        async with _app(make_stub()) as (http, metrics, _):
            await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)
            return metrics

    metrics = run(scenario())

    assert (
        value(
            metrics,
            "sluice_router_http_requests_total",
            {"method": "POST", "route": "/v1/chat/completions", "status": "200"},
        )
        == 1
    )
    assert value(metrics, "sluice_router_http_requests_in_flight") == 0
    assert (
        value(
            metrics,
            "sluice_inference_requests_total",
            {"streaming": "false", "outcome": "success", "operation": "chat"},
        )
        == 1
    )
    assert value(metrics, "sluice_inference_prompt_tokens_total") == 3
    assert value(metrics, "sluice_inference_completion_tokens_total") == 2
    assert value(metrics, "sluice_inference_time_to_first_token_seconds_count") == 0


def test_malformed_request_counts_http_but_not_inference():
    async def scenario():
        async with _app(make_stub()) as (http, metrics, _):
            await http.post(
                "/v1/chat/completions",
                json={**BODY, "model": "nope"},
                headers=HEADERS,
            )
            return metrics

    metrics = run(scenario())

    assert (
        value(
            metrics,
            "sluice_router_http_requests_total",
            {"method": "POST", "route": "/v1/chat/completions", "status": "404"},
        )
        == 1
    )
    assert (
        value(
            metrics,
            "sluice_inference_requests_total",
            {"streaming": "false", "outcome": "success", "operation": "chat"},
        )
        is None
    )
    assert value(metrics, "sluice_inference_requests_in_flight") == 0


def test_upstream_http_error_is_counted():
    async def scenario():
        async with _app(make_stub(fail=500)) as (http, metrics, _):
            await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)
            return metrics

    metrics = run(scenario())

    assert (
        value(
            metrics,
            "sluice_router_upstream_errors_total",
            {"endpoint": "chat_completions", "reason": "http_status"},
        )
        == 1
    )
    assert (
        value(
            metrics,
            "sluice_inference_requests_total",
            {"streaming": "false", "outcome": "upstream_error", "operation": "chat"},
        )
        == 1
    )


def test_upstream_timeout_is_counted():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    async def scenario():
        metrics = RouterMetrics()
        app = create_app(
            httpx.MockTransport(handler),
            verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
            accounting=RecordingSink(),
            metrics=metrics,
            routing=static_routing(),
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as http,
        ):
            await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)
        return metrics

    metrics = run(scenario())

    assert (
        value(
            metrics,
            "sluice_router_upstream_timeouts_total",
            {"endpoint": "chat_completions"},
        )
        == 1
    )
    assert (
        value(
            metrics,
            "sluice_inference_requests_total",
            {"streaming": "false", "outcome": "timeout", "operation": "chat"},
        )
        == 1
    )


def test_streaming_metrics_include_completion_and_ttft():
    async def scenario():
        async with _app(make_stub(delay=0.05)) as (http, metrics, _):
            async with http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response:
                await response.aread()
            return metrics

    metrics = run(scenario())

    assert (
        value(
            metrics,
            "sluice_inference_requests_total",
            {"streaming": "true", "outcome": "success", "operation": "chat"},
        )
        == 1
    )
    assert value(metrics, "sluice_inference_time_to_first_token_seconds_count") == 1
    ttft_sum = value(metrics, "sluice_inference_time_to_first_token_seconds_sum")
    assert ttft_sum >= 0.04
    duration_sum = value(
        metrics,
        "sluice_inference_request_duration_seconds_sum",
        {"streaming": "true", "operation": "chat"},
    )
    assert duration_sum >= 0.05
    assert value(metrics, "sluice_inference_completion_tokens_total") == 2
    assert value(metrics, "sluice_inference_requests_in_flight") == 0


def test_missing_streaming_usage_is_not_counted_as_tokens():
    async def scenario():
        async with _app(make_stub(usage=False)) as (http, metrics, _):
            async with http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response:
                await response.aread()
            return metrics

    metrics = run(scenario())

    assert value(metrics, "sluice_inference_prompt_tokens_total") == 0
    assert (
        value(
            metrics,
            "sluice_inference_usage_unavailable_total",
            {"status": "unavailable"},
        )
        == 1
    )
    assert value(metrics, "sluice_inference_time_to_first_token_seconds_count") == 1


def test_client_disconnect_outcome_counts_interruption():
    metrics = RouterMetrics()
    tracker = InferenceTracker(metrics, streaming=True)

    tracker.finish("client_disconnect", usage_status="incomplete")

    assert value(metrics, "sluice_inference_stream_interruptions_total") == 1
    assert value(metrics, "sluice_inference_requests_in_flight") == 0
    assert (
        value(
            metrics,
            "sluice_inference_usage_unavailable_total",
            {"status": "incomplete"},
        )
        == 1
    )
    assert (
        value(
            metrics,
            "sluice_inference_requests_total",
            {"streaming": "true", "outcome": "client_disconnect", "operation": "chat"},
        )
        == 1
    )


def test_accounting_delivery_metrics_and_queue_gauges():
    metrics = RouterMetrics()
    responses = []

    def handler(request):
        responses.append(request)
        if len(responses) == 1:
            return httpx.Response(503)
        return httpx.Response(201, json={"duplicate": False})

    async def scenario():
        sink = HttpAccountingSink(
            "http://api:8000",
            "token",
            transport=httpx.MockTransport(handler),
            metrics=metrics,
        )
        app = create_app(
            httpx.ASGITransport(app=make_stub()),
            verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
            accounting=sink,
            metrics=metrics,
            routing=static_routing(),
        )
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as http:
                await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)
            await asyncio.sleep(0.5)
        return metrics

    metrics = run(scenario())

    assert value(metrics, "sluice_accounting_events_created_total") == 1
    assert value(metrics, "sluice_accounting_events_enqueued_total") == 1
    assert (
        value(
            metrics,
            "sluice_accounting_events_delivered_total",
            {"result": "persisted"},
        )
        == 1
    )
    assert value(metrics, "sluice_accounting_delivery_attempts_total") == 2
    assert value(metrics, "sluice_accounting_retries_total") == 1
    assert value(metrics, "sluice_accounting_queue_capacity") == 1000
    assert value(metrics, "sluice_accounting_queue_depth") == 0
    assert value(metrics, "sluice_accounting_delivery_duration_seconds_count") == 2


def test_queue_overflow_is_counted():
    metrics = RouterMetrics()
    sink = HttpAccountingSink(
        "http://api:8000",
        "token",
        queue_size=1,
        transport=httpx.MockTransport(lambda request: httpx.Response(201)),
        metrics=metrics,
    )

    async def scenario():
        await sink.record(_event("req-1"))
        await sink.record(_event("req-2"))
        await sink.aclose()

    run(scenario())

    assert value(metrics, "sluice_accounting_events_created_total") == 2
    assert value(metrics, "sluice_accounting_events_enqueued_total") == 1
    assert (
        value(
            metrics,
            "sluice_accounting_events_dropped_total",
            {"reason": "queue_overflow"},
        )
        == 1
    )


def _event(request_id: str):
    from datetime import UTC, datetime

    from sluice_router.accounting import UsageEvent

    now = datetime.now(UTC)
    return UsageEvent(
        request_id=request_id,
        requested_model="model",
        streaming=False,
        outcome="success",
        status_code=200,
        started_at=now,
        completed_at=now,
        duration_ms=1,
        usage_status="complete",
        prompt_tokens=1,
        completion_tokens=1,
        total_tokens=2,
    )


def test_arbitrary_paths_do_not_become_labels():
    async def scenario():
        async with _app(make_stub()) as (http, metrics, _):
            await http.get("/arbitrary/path/123", headers=HEADERS)
            return metrics

    metrics = run(scenario())

    rendered = metrics.render().decode()
    labels = [
        str(value)
        for family in text_string_to_metric_families(rendered)
        for sample in family.samples
        for value in sample.labels.values()
    ]
    assert all("arbitrary" not in value and "123" not in value for value in labels)
