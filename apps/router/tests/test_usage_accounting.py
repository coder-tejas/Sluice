import asyncio
import json
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from sluice_router.accounting import AccountingSink
from sluice_router.auth import KeyInfo, StaticVerifier
from sluice_router.main import create_app
from tests.conftest import RecordingSink
from tests.routing_helpers import static_routing

TEST_KEY = "sk-sluice-testkey"
TEST_INFO = KeyInfo(key_id=7, key_prefix="sk-sluice-test")


def run(coro):
    return asyncio.run(coro)


def make_stub(
    *,
    nonstream_usage="valid",
    stream_usage=True,
    stream_mode="normal",
) -> FastAPI:
    stub = FastAPI()

    @stub.post("/v1/chat/completions")
    async def completions(request: Request):
        body = await request.json()

        if body.get("stream"):
            include_usage = bool(
                (body.get("stream_options") or {}).get("include_usage")
            )
            chunks = [
                {
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {"content": "Hé"}}],
                },
                {
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {"content": "llo!"}}],
                },
                {
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                },
            ]
            if include_usage and stream_usage:
                chunks.append(
                    {
                        "object": "chat.completion.chunk",
                        "choices": [],
                        "usage": {
                            "prompt_tokens": 11,
                            "completion_tokens": 4,
                            "total_tokens": 15,
                        },
                    }
                )
            raw = b"".join(
                f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode()
                for chunk in chunks
            )
            if stream_mode != "no_done":
                raw += b"data: [DONE]\n\n"

            async def events():
                if stream_mode == "fragmented":
                    for index in range(0, len(raw), 7):
                        yield raw[index : index + 7]
                elif stream_mode == "error_midway":
                    yield raw[:20]
                    raise RuntimeError("upstream stream broke")
                else:
                    yield raw

            return StreamingResponse(events(), media_type="text/event-stream")

        payload = {
            "id": "chatcmpl-stub",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "Hello!"},
                    "finish_reason": "stop",
                }
            ],
        }
        if nonstream_usage == "valid":
            payload["usage"] = {
                "prompt_tokens": 3,
                "completion_tokens": 2,
                "total_tokens": 5,
            }
        elif nonstream_usage == "malformed":
            payload["usage"] = {
                "prompt_tokens": "3",
                "completion_tokens": 2,
                "total_tokens": 5,
            }
        return payload

    return stub


@asynccontextmanager
async def _router(stub, sink=None):
    sink = sink or RecordingSink()
    router = create_app(
        httpx.ASGITransport(app=stub),
        verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
        accounting=sink,
        routing=static_routing(),
    )
    async with (
        router.router.lifespan_context(router),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=router), base_url="http://router"
        ) as http,
    ):
        yield http, sink


def _stream_text(body: bytes) -> str:
    text = ""
    for line in body.decode().splitlines():
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        payload = json.loads(line[6:])
        for choice in payload.get("choices") or []:
            text += (choice.get("delta") or {}).get("content") or ""
    return text


HEADERS = {"Authorization": f"Bearer {TEST_KEY}"}
BODY = {
    "model": "qwen2.5-0.5b-instruct",
    "messages": [{"role": "user", "content": "hi"}],
    "max_tokens": 8,
}


def test_non_streaming_records_authoritative_usage():
    async def scenario():
        async with _router(make_stub()) as (http, sink):
            response = await http.post(
                "/v1/chat/completions", json=BODY, headers=HEADERS
            )
        return response, sink.events

    response, events = run(scenario())

    assert response.status_code == 200
    assert response.json()["usage"]["total_tokens"] == 5
    assert len(events) == 1
    event = events[0]
    assert event.usage_status == "complete"
    assert event.total_tokens == 5
    assert event.api_key_id == 7
    assert event.streaming is False
    assert event.outcome == "success"
    assert event.status_code == 200
    assert event.request_id


def test_non_streaming_without_usage_is_explicitly_unavailable():
    async def scenario():
        async with _router(make_stub(nonstream_usage="none")) as (http, sink):
            await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)
        return sink.events

    (event,) = run(scenario())

    assert event.usage_status == "unavailable"
    assert event.prompt_tokens is None
    assert event.total_tokens is None


def test_malformed_usage_is_not_trusted():
    async def scenario():
        async with _router(make_stub(nonstream_usage="malformed")) as (http, sink):
            await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)
        return sink.events

    (event,) = run(scenario())

    assert event.usage_status == "unavailable"
    assert event.total_tokens is None


def test_upstream_error_is_recorded_with_status():
    stub = FastAPI()

    @stub.post("/v1/chat/completions")
    async def completions():
        return JSONResponse(status_code=500, content={"error": {"message": "boom"}})

    async def scenario():
        async with _router(stub) as (http, sink):
            response = await http.post(
                "/v1/chat/completions", json=BODY, headers=HEADERS
            )
        return response, sink.events

    response, events = run(scenario())

    assert response.status_code == 500
    (event,) = events
    assert event.outcome == "upstream_error"
    assert event.status_code == 500
    assert event.usage_status == "unavailable"


def test_upstream_timeout_is_recorded_as_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    async def scenario():
        sink = RecordingSink()
        router = create_app(
            httpx.MockTransport(handler),
            verifier=StaticVerifier({TEST_KEY: TEST_INFO}),
            accounting=sink,
            routing=static_routing(),
        )
        async with (
            router.router.lifespan_context(router),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=router), base_url="http://router"
            ) as http,
        ):
            response = await http.post(
                "/v1/chat/completions", json=BODY, headers=HEADERS
            )
        return response, sink.events

    response, events = run(scenario())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "upstream_unavailable"
    (event,) = events
    assert event.outcome == "timeout"


def test_streaming_usage_is_captured_and_hidden_from_client():
    async def scenario():
        async with (
            _router(make_stub()) as (http, sink),
            http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response,
        ):
            body = b"".join([chunk async for chunk in response.aiter_bytes()])
        return body, sink.events

    body, events = run(scenario())

    assert b'"usage"' not in body
    assert b"[DONE]" in body
    assert _stream_text(body) == "Héllo!"
    (event,) = events
    assert event.streaming is True
    assert event.usage_status == "complete"
    assert event.total_tokens == 15
    assert event.outcome == "success"


def test_client_requested_usage_chunk_is_forwarded():
    async def scenario():
        async with (
            _router(make_stub()) as (http, sink),
            http.stream(
                "POST",
                "/v1/chat/completions",
                json={
                    **BODY,
                    "stream": True,
                    "stream_options": {"include_usage": True},
                },
                headers=HEADERS,
            ) as response,
        ):
            body = b"".join([chunk async for chunk in response.aiter_bytes()])
        return body, sink.events

    body, events = run(scenario())

    assert b'"usage"' in body
    (event,) = events
    assert event.usage_status == "complete"
    assert event.total_tokens == 15


def test_streaming_without_runtime_usage_is_unavailable():
    async def scenario():
        async with (
            _router(make_stub(stream_usage=False)) as (http, sink),
            http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response,
        ):
            await response.aread()
        return sink.events

    (event,) = run(scenario())

    assert event.outcome == "success"
    assert event.usage_status == "unavailable"
    assert event.total_tokens is None


def test_fragmented_utf8_stream_reconstructs_content():
    async def scenario():
        async with (
            _router(make_stub(stream_mode="fragmented")) as (http, sink),
            http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response,
        ):
            body = b"".join([chunk async for chunk in response.aiter_bytes()])
        return body, sink.events

    body, events = run(scenario())

    assert _stream_text(body) == "Héllo!"
    assert b"[DONE]" in body
    (event,) = events
    assert event.usage_status == "complete"


def test_stream_ending_without_done_is_flagged():
    async def scenario():
        async with (
            _router(make_stub(stream_mode="no_done", stream_usage=False)) as (
                http,
                sink,
            ),
            http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response,
        ):
            await response.aread()
        return sink.events

    (event,) = run(scenario())

    assert event.outcome == "upstream_error"
    assert event.usage_status == "incomplete"


def test_midstream_failure_is_recorded_once():
    async def scenario():
        async with _router(make_stub(stream_mode="error_midway")) as (http, sink):
            try:
                async with http.stream(
                    "POST",
                    "/v1/chat/completions",
                    json={**BODY, "stream": True},
                    headers=HEADERS,
                ) as response:
                    await response.aread()
            except RuntimeError as exc:
                assert "broke" in str(exc)
        return sink.events

    events = run(scenario())

    assert len(events) == 1
    assert events[0].outcome == "internal_error"
    assert events[0].usage_status in {"incomplete", "unavailable"}


def test_client_disconnect_records_one_incomplete_event():
    async def scenario():
        async with (
            _router(make_stub()) as (http, sink),
            http.stream(
                "POST",
                "/v1/chat/completions",
                json={**BODY, "stream": True},
                headers=HEADERS,
            ) as response,
        ):
            iterator = response.aiter_bytes()
            await iterator.__anext__()
        return sink.events

    events = run(scenario())

    assert len(events) == 1
    assert events[0].outcome in {"client_disconnect", "success"}
    assert events[0].usage_status in {"incomplete", "complete"}


def test_rejected_requests_are_not_recorded():
    async def scenario():
        async with _router(make_stub()) as (http, sink):
            await http.post(
                "/v1/chat/completions",
                json={**BODY, "model": "nope"},
                headers=HEADERS,
            )
            await http.post("/v1/chat/completions", content=b"{bad", headers=HEADERS)
        return sink.events

    assert run(scenario()) == []


class FailingSink(AccountingSink):
    async def record(self, event):
        raise RuntimeError("accounting transport down")


def test_accounting_failure_does_not_break_inference():
    async def scenario():
        async with _router(make_stub(), sink=FailingSink()) as (http, _):
            return await http.post("/v1/chat/completions", json=BODY, headers=HEADERS)

    response = run(scenario())

    assert response.status_code == 200
    assert response.json()["usage"]["total_tokens"] == 5
