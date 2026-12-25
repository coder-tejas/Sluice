import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from sluice_router.auth import KeyInfo, StaticVerifier
from sluice_router.main import create_app
from sluice_router.routing import (
    HttpRoutingTable,
    ModelUnavailableError,
    NoWorkerError,
    RoutingFetchError,
    RoutingTable,
    StaleRoutingError,
    UnknownModelError,
)
from tests.conftest import RecordingSink
from tests.routing_helpers import MODEL, snapshot_payload

TEST_KEY = "sk-sluice-testkey"
TEST_INFO = KeyInfo(key_id=7, key_prefix="sk-sluice-test")
HEADERS = {"Authorization": f"Bearer {TEST_KEY}"}
BODY = {"model": MODEL, "messages": [{"role": "user", "content": "hi"}]}


def run(coro):
    return asyncio.run(coro)


def table(payload=None, **kwargs) -> RoutingTable:
    async def loader():
        if isinstance(payload, Exception):
            raise payload
        return payload if payload is not None else snapshot_payload()

    return RoutingTable(loader, **kwargs)


def two_worker_payload() -> dict:
    payload = snapshot_payload()
    payload["deployments"].append(
        {
            "deployment_id": 2,
            "model_id": 1,
            "version_id": 1,
            "model": MODEL,
            "model_version": "1.0.0",
            "runtime": "llama_cpp_external",
            "worker_endpoint": "http://b:8080",
            "upstream_model": None,
        }
    )
    return payload


def test_loads_snapshot_and_selects_worker():
    async def scenario():
        routing = table()
        assert await routing.load_once() is True
        lease = routing.acquire(MODEL)
        try:
            assert lease.entry.worker_endpoint == "http://worker:8080"
            assert lease.entry.deployment_id == 1
            assert routing.in_flight(1) == 1
        finally:
            lease.release()
        assert routing.in_flight(1) == 0

    run(scenario())


def test_unknown_model_and_version_are_distinct():
    async def scenario():
        routing = table()
        await routing.load_once()
        with pytest.raises(UnknownModelError):
            routing.acquire("nope")
        with pytest.raises(UnknownModelError):
            routing.acquire(f"{MODEL}@9.9.9")

    run(scenario())


def test_ready_version_without_deployment_is_unavailable():
    async def scenario():
        payload = snapshot_payload()
        payload["deployments"] = []
        routing = table(payload)
        await routing.load_once()
        with pytest.raises(ModelUnavailableError):
            routing.acquire(MODEL)

    run(scenario())


def test_unsupported_runtime_and_bad_endpoint_are_not_routable():
    async def scenario():
        payload = snapshot_payload()
        payload["deployments"][0]["runtime"] = "tensorrt"
        await_routing = table(payload)
        await await_routing.load_once()
        with pytest.raises(ModelUnavailableError):
            await_routing.acquire(MODEL)

        payload = snapshot_payload()
        payload["deployments"][0]["worker_endpoint"] = "http://user:pass@w:8080"
        auth_routing = table(payload)
        await auth_routing.load_once()
        with pytest.raises(ModelUnavailableError):
            auth_routing.acquire(MODEL)

    run(scenario())


def test_round_robin_and_exclusion():
    async def scenario():
        routing = table(two_worker_payload())
        await routing.load_once()
        first = routing.acquire(MODEL)
        second = routing.acquire(MODEL)
        try:
            assert {
                first.entry.deployment_id,
                second.entry.deployment_id,
            } == {1, 2}
            with pytest.raises(NoWorkerError):
                routing.acquire(MODEL, frozenset({1, 2}))
        finally:
            first.release()
            second.release()

    run(scenario())


def test_version_pinning_and_latest_ready_version():
    async def scenario():
        payload = snapshot_payload()
        payload["models"][0]["versions"].append(
            {"version": "2.0.0", "version_id": 2, "ready": True}
        )
        payload["deployments"].append(
            {
                "deployment_id": 2,
                "model_id": 1,
                "version_id": 2,
                "model": MODEL,
                "model_version": "2.0.0",
                "runtime": "llama_cpp_external",
                "worker_endpoint": "http://v2:8080",
                "upstream_model": "served-v2",
            }
        )
        routing = table(payload)
        await routing.load_once()

        latest = routing.acquire(MODEL)
        pinned = routing.acquire(f"{MODEL}@1.0.0")
        try:
            assert latest.entry.version_id == 2
            assert latest.entry.upstream_name == "served-v2"
            assert pinned.entry.version_id == 1
            assert pinned.entry.upstream_name == MODEL
        finally:
            latest.release()
            pinned.release()

    run(scenario())


def test_capabilities_gate_chat_and_embeddings_selection():
    async def scenario():
        payload = snapshot_payload()
        payload["deployments"][0]["capabilities"] = ["chat"]
        payload["deployments"].append(
            {
                "deployment_id": 2,
                "model_id": 1,
                "version_id": 1,
                "model": MODEL,
                "model_version": "1.0.0",
                "runtime": "llama_cpp_external",
                "worker_endpoint": "http://embed:8080",
                "capabilities": ["embeddings"],
                "upstream_model": None,
            }
        )
        routing = table(payload)
        await routing.load_once()
        chat = routing.acquire(MODEL)
        embed = routing.acquire(MODEL, operation="embeddings")
        try:
            assert chat.entry.deployment_id == 1
            assert embed.entry.deployment_id == 2
        finally:
            chat.release()
            embed.release()

        chat_only = table(snapshot_payload())
        await chat_only.load_once()
        with pytest.raises(ModelUnavailableError):
            # The default snapshot payload has no capabilities key, so the
            # router treats it as chat-only.
            chat_only.acquire(MODEL, operation="embeddings")

        unknown = snapshot_payload()
        unknown["deployments"][0]["capabilities"] = ["vision"]
        unsupported = table(unknown)
        await unsupported.load_once()
        assert unsupported.snapshot.eligible_deployments == 0
        with pytest.raises(ModelUnavailableError):
            unsupported.acquire(MODEL)

    run(scenario())


def test_cooldown_skips_failed_worker_until_success_marks_it():
    async def scenario():
        routing = table(two_worker_payload(), cooldown=30.0)
        await routing.load_once()
        routing.mark_failure(1)
        lease = routing.acquire(MODEL)
        try:
            assert lease.entry.deployment_id == 2
        finally:
            lease.release()
        routing.mark_success(2)
        routing.mark_success(1)
        seen = set()
        for _ in range(2):
            item = routing.acquire(MODEL)
            seen.add(item.entry.deployment_id)
            item.release()
        assert seen == {1, 2}

    run(scenario())


def test_last_known_good_survives_failed_refresh():
    async def scenario():
        payload = snapshot_payload()
        failing = {"now": False}

        async def loader():
            if failing["now"]:
                raise RoutingFetchError("control plane down")
            return payload

        routing = RoutingTable(loader, max_age=60.0)
        assert await routing.load_once() is True
        failing["now"] = True
        assert await routing.load_once() is False
        lease = routing.acquire(MODEL)
        lease.release()

    run(scenario())


def test_malformed_refresh_keeps_previous_snapshot():
    async def scenario():
        payload = snapshot_payload()
        malformed = {"now": False}

        async def loader():
            if malformed["now"]:
                return {"revision": "broken"}
            return payload

        routing = RoutingTable(loader)
        await routing.load_once()
        malformed["now"] = True
        assert await routing.load_once() is False
        assert routing.snapshot.revision == "test-revision"

    run(scenario())


def test_stale_snapshot_fails_closed():
    async def scenario():
        routing = table(max_age=0.02)
        await routing.load_once()
        await asyncio.sleep(0.05)
        with pytest.raises(StaleRoutingError):
            routing.acquire(MODEL)
        with pytest.raises(StaleRoutingError):
            routing.route_ids()

    run(scenario())


def test_empty_snapshot_is_authoritative():
    async def scenario():
        routing = table(snapshot_payload(models=[], deployments=[]))
        await routing.load_once()
        assert routing.route_ids() == []
        with pytest.raises(UnknownModelError):
            routing.acquire(MODEL)

    run(scenario())


def test_http_table_sends_token_and_loads_snapshot():
    def handler(request: httpx.Request):
        assert request.url.path == "/v1/routing/snapshot"
        assert request.headers["X-Internal-Token"] == "secret"
        return httpx.Response(200, json=snapshot_payload())

    async def scenario():
        routing = HttpRoutingTable(
            "http://control:8000",
            "secret",
            transport=httpx.MockTransport(handler),
        )
        assert await routing.load_once() is True
        assert routing.route_ids() == [MODEL, f"{MODEL}@1.0.0"]
        await routing.aclose()

    run(scenario())


def test_http_table_rejects_bad_token_without_snapshot():
    seen = []

    def handler(request: httpx.Request):
        seen.append(request.headers["X-Internal-Token"])
        return httpx.Response(401, json={"detail": "nope"})

    async def scenario():
        routing = HttpRoutingTable(
            "http://control:8000",
            "wrong",
            transport=httpx.MockTransport(handler),
        )
        assert await routing.load_once() is False
        with pytest.raises(StaleRoutingError):
            routing.acquire(MODEL)
        await routing.aclose()

    run(scenario())
    assert seen == ["wrong"]


def make_client(handler, payload, transport=None) -> tuple:
    routing = table(payload, cooldown=0.0)
    app = create_app(
        transport or httpx.MockTransport(handler),
        verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
        accounting=RecordingSink(),
        routing=routing,
    )
    return app


def test_timeout_fails_over_to_alternate_worker():
    calls = []

    def handler(request: Request):
        calls.append(request.url.host)
        if request.url.host == "a":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(
            200,
            json={
                "id": "x",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    async def scenario():
        payload = two_worker_payload()
        payload["deployments"][0]["worker_endpoint"] = "http://a:8080"
        app = make_client(handler, payload)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            response = await client.post(
                "/v1/chat/completions", json=BODY, headers=HEADERS
            )
        return response

    response = run(scenario())
    assert response.status_code == 200
    assert calls == ["a", "b"]


def test_retryable_503_fails_over_but_400_does_not():
    calls = []

    def handler(request: Request):
        calls.append(request.url.host)
        if request.url.host == "a":
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, json={"id": "x", "choices": []})

    async def scenario():
        payload = two_worker_payload()
        payload["deployments"][0]["worker_endpoint"] = "http://a:8080"
        app = make_client(handler, payload)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post("/v1/chat/completions", json=BODY, headers=HEADERS)

    assert run(scenario()).status_code == 200
    assert calls == ["a", "b"]

    calls.clear()

    def client_error(request: Request):
        calls.append(request.url.host)
        return httpx.Response(400, json={"error": "bad"})

    async def bad_request_scenario():
        payload = two_worker_payload()
        payload["deployments"][0]["worker_endpoint"] = "http://a:8080"
        app = make_client(client_error, payload)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post("/v1/chat/completions", json=BODY, headers=HEADERS)

    assert run(bad_request_scenario()).status_code == 400
    assert calls == ["a"]


def test_attempts_are_bounded_when_all_workers_fail():
    calls = []

    def handler(request: Request):
        calls.append(request.url.host)
        return httpx.Response(503, json={"error": "busy"})

    async def scenario():
        payload = two_worker_payload()
        payload["deployments"][0]["worker_endpoint"] = "http://a:8080"
        app = make_client(handler, payload)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post("/v1/chat/completions", json=BODY, headers=HEADERS)

    assert run(scenario()).status_code == 503
    assert len(calls) == 2


def test_streaming_fails_over_before_first_byte():
    calls = []
    worker = FastAPI()

    @worker.post("/v1/chat/completions")
    async def completions(request: Request):
        calls.append(request.url.hostname)
        if request.url.hostname == "a":
            return JSONResponse({"error": "busy"}, status_code=503)

        async def events():
            body = json.dumps(
                {
                    "id": "x",
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {"content": "Hi"}}],
                }
            )
            yield f"data: {body}\n\n".encode()
            yield b"data: [DONE]\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    async def scenario():
        payload = two_worker_payload()
        payload["deployments"][0]["worker_endpoint"] = "http://a:8080"
        app = make_client(None, payload, transport=httpx.ASGITransport(app=worker))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
            client.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response,
        ):
            body = b"".join([chunk async for chunk in response.aiter_raw()])
        return response.status_code, body

    status, body = run(scenario())
    assert status == 200
    assert b"Hi" in body
    assert calls == ["a", "b"]


def test_worker_endpoint_rewrites_upstream_model_only_when_configured():
    seen = []

    def handler(request: Request):
        seen.append(json.loads(request.content)["model"])
        return httpx.Response(
            200, json={"id": "x", "model": "served-name", "choices": []}
        )

    async def scenario():
        payload = snapshot_payload()
        payload["deployments"][0]["upstream_model"] = "served-name"
        app = make_client(handler, payload)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://router"
            ) as client,
        ):
            return await client.post(
                "/v1/chat/completions",
                json={**BODY, "model": f"{MODEL}@1.0.0"},
                headers=HEADERS,
            )

    response = run(scenario())
    assert response.status_code == 200
    assert response.json()["model"] == f"{MODEL}@1.0.0"
    assert seen == ["served-name"]
