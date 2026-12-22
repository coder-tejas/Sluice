"""Pure ASGI metrics middleware.

Running at the ASGI layer keeps streaming responses intact and resolves the
matched route template for labels. The route path is never taken from the raw
request URL, so arbitrary client paths cannot create metric series.
"""

import re
import time

from app.core.metrics import METRICS

INGEST_PATH = "/v1/usage/events"
_PARAM = re.compile(r"\{[^/{}]+\}")


def normalized_route(scope) -> str:
    """Return the full route template, including any include_router prefix.

    FastAPI/Starlette expose only the inner route path on the scope in this
    version, so the mounted prefix is recovered by matching the template
    against a suffix of the request path. Client input never enters the label.
    """
    route = scope.get("route")
    template = getattr(route, "path", None)
    if not template:
        return "unmatched"
    pattern = "^"
    position = 0
    for match in _PARAM.finditer(template):
        pattern += re.escape(template[position : match.start()]) + "[^/]+"
        position = match.end()
    pattern += re.escape(template[position:]) + "$"
    matcher = re.compile(pattern)
    segments = scope.get("path", "").split("/")
    for index in range(1, len(segments)):
        suffix = "/" + "/".join(segments[index:])
        if matcher.match(suffix):
            prefix = "/" + "/".join(segments[1:index])
            return f"{prefix}/{template.lstrip('/')}"
    return template


class MetricsMiddleware:
    def __init__(self, app, metrics=METRICS):
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") == "/metrics":
            return await self.app(scope, receive, send)

        method = scope.get("method", "GET")
        status = 500
        started = time.monotonic()
        self.metrics.http_in_flight.inc()

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            route = normalized_route(scope)
            self.metrics.http_requests.labels(
                method=method, route=route, status=str(status)
            ).inc()
            self.metrics.http_request_duration.labels(
                method=method, route=route
            ).observe(time.monotonic() - started)
            self.metrics.http_in_flight.dec()

            if scope.get("path") == INGEST_PATH:
                reason = {401: "unauthorized", 422: "validation", 503: "disabled"}.get(
                    status
                )
                if reason is not None:
                    self.metrics.usage_rejected.labels(reason=reason).inc()
