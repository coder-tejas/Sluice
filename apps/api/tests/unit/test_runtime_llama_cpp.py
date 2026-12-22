import asyncio

import httpx

from app.runtime import LlamaCppExternalRuntime
from app.runtime.base import WorkerHealth


def run(coro):
    return asyncio.run(coro)


def _runtime(handler) -> LlamaCppExternalRuntime:
    return LlamaCppExternalRuntime(timeout=1.0, transport=httpx.MockTransport(handler))


def test_healthy_worker():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"status": "ok"})

    health = run(_runtime(handler).check_health("http://worker:8080"))

    assert health == WorkerHealth(True)
    assert seen["url"] == "http://worker:8080/health"


def test_trailing_slash_is_normalised():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200)

    run(_runtime(handler).check_health("http://worker:8080/"))

    assert seen["url"] == "http://worker:8080/health"


def test_loading_worker_is_not_ready():
    def handler(request):
        return httpx.Response(503)

    health = run(_runtime(handler).check_health("http://worker:8080"))

    assert health.healthy is False
    assert "loading" in (health.reason or "")


def test_unexpected_status_is_failure():
    def handler(request):
        return httpx.Response(500)

    health = run(_runtime(handler).check_health("http://worker:8080"))

    assert health.healthy is False
    assert "HTTP 500" in (health.reason or "")


def test_timeout_is_reported_as_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    health = run(_runtime(handler).check_health("http://worker:8080"))

    assert health.healthy is False
    assert "timed out" in (health.reason or "")


def test_connection_error_is_reported_as_unreachable():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    health = run(_runtime(handler).check_health("http://worker:8080"))

    assert health.healthy is False
    assert "unreachable" in (health.reason or "")


def test_external_runtime_does_not_manage_processes():
    runtime = _runtime(lambda request: httpx.Response(200))

    assert runtime.manages_processes is False
    assert run(runtime.start("http://worker:8080", {})) == WorkerHealth(True)
    assert run(runtime.stop("http://worker:8080")) is None
