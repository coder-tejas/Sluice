import asyncio
from datetime import UTC, datetime

import httpx

from sluice_router.accounting import HttpAccountingSink, NullAccountingSink, UsageEvent


def run(coro):
    return asyncio.run(coro)


def _event(request_id: str = "req-1") -> UsageEvent:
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
        completion_tokens=2,
        total_tokens=3,
        api_key_id=7,
    )


def _sink(handler, **kwargs) -> HttpAccountingSink:
    return HttpAccountingSink(
        "http://api:8000",
        "secret-token",
        transport=httpx.MockTransport(handler),
        shutdown_timeout=2.0,
        **kwargs,
    )


def test_delivers_event_with_token_and_serialised_timestamps():
    seen = {}

    def handler(request):
        seen["token"] = request.headers["x-internal-token"]
        seen["body"] = request.content.decode()
        return httpx.Response(201, json={"duplicate": False})

    async def scenario():
        sink = _sink(handler)
        await sink.start()
        await sink.record(_event())
        await sink.aclose()
        return sink

    sink = run(scenario())

    assert sink.counters["persisted"] == 1
    assert seen["token"] == "secret-token"
    assert '"request_id":"req-1"' in seen["body"]
    assert "T" in seen["body"]  # ISO timestamps, not raw datetimes


def test_retries_transient_failures_then_succeeds():
    attempts = []

    def handler(request):
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(503)
        return httpx.Response(201, json={"duplicate": False})

    async def scenario():
        sink = _sink(handler)
        await sink.start()
        await sink.record(_event())
        await sink.aclose()
        return sink

    sink = run(scenario())

    assert len(attempts) == 3
    assert sink.counters["retries"] == 2
    assert sink.counters["persisted"] == 1


def test_conflict_is_not_retried():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(409)

    async def scenario():
        sink = _sink(handler)
        await sink.start()
        await sink.record(_event())
        await sink.aclose()
        return sink

    sink = run(scenario())

    assert len(attempts) == 1
    assert sink.counters["conflicts"] == 1
    assert sink.counters["persisted"] == 0


def test_client_error_is_rejected_without_retry():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(401)

    async def scenario():
        sink = _sink(handler)
        await sink.start()
        await sink.record(_event())
        await sink.aclose()
        return sink

    sink = run(scenario())

    assert len(attempts) == 1
    assert sink.counters["rejected"] == 1


def test_exhausted_retries_are_counted_as_dropped():
    attempts = []

    def handler(request):
        attempts.append(1)
        raise httpx.ConnectError("refused", request=request)

    async def scenario():
        sink = _sink(handler, max_attempts=2)
        await sink.start()
        await sink.record(_event())
        await sink.aclose()
        return sink

    sink = run(scenario())

    assert len(attempts) == 2
    assert sink.counters["dropped"] == 1


def test_full_queue_drops_instead_of_blocking():
    sink = _sink(lambda request: httpx.Response(201), queue_size=1)

    run(sink.record(_event("req-1")))
    run(sink.record(_event("req-2")))

    assert sink.counters["received"] == 2
    assert sink.counters["dropped"] == 1
    run(sink.aclose())


def test_null_sink_is_a_noop():
    async def scenario():
        sink = NullAccountingSink()
        await sink.start()
        await sink.record(_event())
        await sink.aclose()

    run(scenario())
