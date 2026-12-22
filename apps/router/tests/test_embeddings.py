import asyncio

import httpx

from sluice_router.auth import KeyInfo, StaticVerifier
from sluice_router.main import create_app
from sluice_router.metrics import RouterMetrics
from sluice_router.routing import RoutingTable
from tests.conftest import RecordingSink
from tests.routing_helpers import MODEL, snapshot_payload

TEST_KEY = "sk-sluice-testkey"
TEST_INFO = KeyInfo(key_id=7, key_prefix="sk-sluice-test")
HEADERS = {"Authorization": f"Bearer {TEST_KEY}"}


def run(coro):
    return asyncio.run(coro)


def payload_with(capabilities, endpoint="http://worker:8080") -> dict:
    payload = snapshot_payload()
    payload["deployments"][0]["capabilities"] = list(capabilities)
    payload["deployments"][0]["worker_endpoint"] = endpoint
    return payload


def routing_for(payload) -> RoutingTable:
    async def loader():
        return payload

    return RoutingTable(loader)


def embedding_response(model="served-name") -> dict:
    return {
        "object": "list",
        "model": model,
        "data": [{"object": "embedding", "index": 0, "embedding": [0.1, 0.2]}],
        "usage": {"prompt_tokens": 2, "total_tokens": 2},
    }


def make_app(payload, transport, metrics=None, sink=None):
    return create_app(
        transport,
        verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
        accounting=sink or RecordingSink(),
        metrics=metrics,
        routing=routing_for(payload),
    )


def test_embeddings_route_returns_public_model_and_accounts_tokens():
    sink = RecordingSink()
    metrics = RouterMetrics()
    calls = []

    def handler(request: httpx.Request):
        calls.append((request.url.path, dict(request.headers)))
        return httpx.Response(200, json=embedding_response())

    async def scenario():
        app = make_app(
            payload_with(["embeddings"]), httpx.MockTransport(handler), metrics, sink
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            response = await client.post(
                "/v1/embeddings",
                json={"model": MODEL, "input": ["a", "b"]},
                headers=HEADERS,
            )
        assert app.state.routing.in_flight(1) == 0
        return response

    response = run(scenario())
    assert response.status_code == 200
    assert response.json()["model"] == MODEL
    assert response.json()["data"][0]["embedding"] == [0.1, 0.2]
    assert calls[0][0] == "/v1/embeddings"

    assert len(sink.events) == 1
    event = sink.events[0]
    assert event.prompt_tokens == 2
    assert event.completion_tokens == 0
    assert event.total_tokens == 2
    assert event.usage_status == "complete"
    assert event.streaming is False
    assert event.deployment_id == 1
    assert event.model_version_id == 1

    assert (
        metrics.render()
        .decode()
        .count(
            'sluice_inference_requests_total{operation="embeddings",outcome="success",streaming="false"} 1.0'
        )
        == 1
    )


def test_embeddings_rejects_bad_input_without_calling_upstream():
    calls = []

    def handler(request: httpx.Request):
        calls.append(request.url.path)
        return httpx.Response(200, json=embedding_response())

    async def post(body):
        app = make_app(payload_with(["embeddings"]), httpx.MockTransport(handler))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post("/v1/embeddings", json=body, headers=HEADERS)

    cases = [
        ({"model": MODEL}, "missing_input"),
        ({"model": MODEL, "input": ""}, "missing_input"),
        ({"model": MODEL, "input": []}, "missing_input"),
        ({"model": MODEL, "input": 7}, "invalid_input"),
        (
            {"model": MODEL, "input": ["x"] * 2049},
            "input_too_large",
        ),
        ({"model": MODEL, "input": "x", "stream": True}, "unsupported_stream"),
    ]
    for body, code in cases:
        response = run(post(body))
        assert response.status_code == 400, (body, response.text)
        assert response.json()["error"]["code"] == code
    assert calls == []


def test_embeddings_unknown_model_and_wrong_capability_are_503_or_404():
    def handler(request: httpx.Request):
        return httpx.Response(200, json=embedding_response())

    async def post(payload, model):
        app = make_app(payload, httpx.MockTransport(handler))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post(
                "/v1/embeddings", json={"model": model, "input": "x"}, headers=HEADERS
            )

    unknown = run(post(payload_with(["embeddings"]), "nope"))
    assert unknown.status_code == 404

    chat_only = run(post(payload_with(["chat"]), MODEL))
    assert chat_only.status_code == 503
    assert chat_only.json()["error"]["code"] == "model_unavailable"


def test_embeddings_fails_over_before_success():
    calls = []

    def handler(request: httpx.Request):
        calls.append(request.url.host)
        if request.url.host == "a":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json=embedding_response())

    async def scenario():
        payload = payload_with(["embeddings"], endpoint="http://a:8080")
        payload["deployments"].append(
            {
                "deployment_id": 2,
                "model_id": 1,
                "version_id": 1,
                "model": MODEL,
                "model_version": "1.0.0",
                "runtime": "llama_cpp_external",
                "worker_endpoint": "http://b:8080",
                "capabilities": ["embeddings"],
                "upstream_model": None,
            }
        )
        app = make_app(payload, httpx.MockTransport(handler))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            response = await client.post(
                "/v1/embeddings",
                json={"model": MODEL, "input": "x"},
                headers=HEADERS,
            )
            assert app.state.routing.in_flight(1) == 0
            assert app.state.routing.in_flight(2) == 0
        return response

    assert run(scenario()).status_code == 200
    assert calls == ["a", "b"]


def test_embedding_usage_shape_rejects_inconsistent_totals():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "data": [],
                "usage": {"prompt_tokens": 2, "total_tokens": 5},
            },
        )

    sink = RecordingSink()

    async def scenario():
        app = make_app(
            payload_with(["embeddings"]),
            httpx.MockTransport(handler),
            sink=sink,
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post(
                "/v1/embeddings",
                json={"model": MODEL, "input": "x"},
                headers=HEADERS,
            )

    assert run(scenario()).status_code == 200
    assert sink.events[0].usage_status == "unavailable"
    assert sink.events[0].total_tokens is None
