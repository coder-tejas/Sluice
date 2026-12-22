"""Prometheus instrumentation owned by the router.

Every application instance gets its own :class:`CollectorRegistry`, so building
the app repeatedly in tests never re-registers a metric. Labels are limited to
bounded dimensions: HTTP method, route template, status code, streaming flag,
and fixed outcome/reason categories. Request ids, keys, URLs, and exception
text never become labels.
"""

import time
from contextlib import contextmanager

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

LATENCY_BUCKETS = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    30.0,
    60.0,
    120.0,
    300.0,
)
TTFT_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0)
TOKENS_PER_SECOND_BUCKETS = (
    0.5,
    1.0,
    2.0,
    5.0,
    10.0,
    20.0,
    40.0,
    80.0,
    160.0,
    320.0,
    640.0,
)
DELIVERY_BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

CHAT_ROUTE = "/v1/chat/completions"
MODELS_ROUTE = "/v1/models"
UPSTREAM_ENDPOINT = "chat_completions"


class RouterMetricsMiddleware:
    """Counts every HTTP request, including auth failures and 404s.

    Pure ASGI so streaming bodies are untouched; duration completes when the
    response (including an SSE stream) finishes. Route labels come from the
    matched route template, never from the raw path.
    """

    def __init__(self, app, metrics: "RouterMetrics"):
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
            route = getattr(scope.get("route"), "path", "unmatched")
            self.metrics.http_requests.labels(
                method=method, route=route, status=str(status)
            ).inc()
            self.metrics.http_request_duration.labels(
                method=method, route=route
            ).observe(time.monotonic() - started)
            self.metrics.http_in_flight.dec()


class InferenceTracker:
    def __init__(
        self, metrics: "RouterMetrics", streaming: bool, operation: str = "chat"
    ):
        self.metrics = metrics
        self.streaming = streaming
        self.operation = operation
        self.started = time.monotonic()
        self.finished = False
        metrics.inference_in_flight.inc()

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def finish(
        self,
        outcome: str,
        usage=None,
        usage_status: str | None = None,
        ttft: float | None = None,
    ) -> None:
        if self.finished:
            return
        self.finished = True
        self.metrics.inference_in_flight.dec()
        streaming = "true" if self.streaming else "false"
        duration = self.elapsed
        self.metrics.inference_requests.labels(
            streaming=streaming, outcome=outcome, operation=self.operation
        ).inc()
        self.metrics.inference_duration.labels(
            streaming=streaming, operation=self.operation
        ).observe(duration)
        if ttft is not None:
            self.metrics.inference_ttft.observe(ttft)
        if usage is not None:
            self.metrics.inference_prompt_tokens.inc(usage.prompt_tokens)
            self.metrics.inference_completion_tokens.inc(usage.completion_tokens)
            if ttft is not None:
                generation = duration - ttft
                if usage.completion_tokens > 0 and generation > 0:
                    self.metrics.inference_tokens_per_second.observe(
                        usage.completion_tokens / generation
                    )
        else:
            self.metrics.inference_usage_unavailable.labels(
                status=usage_status or "unavailable"
            ).inc()
        if outcome == "client_disconnect":
            self.metrics.inference_stream_interruptions.inc()


class RouterMetrics:
    def __init__(self, registry: CollectorRegistry | None = None):
        self.registry = registry or CollectorRegistry()

        self.http_requests = Counter(
            "sluice_router_http_requests_total",
            "HTTP requests handled by the router.",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.http_request_duration = Histogram(
            "sluice_router_http_request_duration_seconds",
            "Router request duration through response completion (seconds).",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.http_in_flight = Gauge(
            "sluice_router_http_requests_in_flight",
            "Router requests currently being served.",
            registry=self.registry,
        )
        self.upstream_requests = Counter(
            "sluice_router_upstream_requests_total",
            "Requests sent to the inference upstream.",
            ["endpoint"],
            registry=self.registry,
        )
        self.upstream_request_duration = Histogram(
            "sluice_router_upstream_request_duration_seconds",
            "Upstream request duration from send until completion (seconds).",
            ["endpoint"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.upstream_errors = Counter(
            "sluice_router_upstream_errors_total",
            "Upstream transport or protocol failures.",
            ["endpoint", "reason"],
            registry=self.registry,
        )
        self.upstream_timeouts = Counter(
            "sluice_router_upstream_timeouts_total",
            "Upstream requests that timed out.",
            ["endpoint"],
            registry=self.registry,
        )

        self.inference_requests = Counter(
            "sluice_inference_requests_total",
            "Inference requests by streaming mode, outcome, and operation.",
            ["streaming", "outcome", "operation"],
            registry=self.registry,
        )
        self.inference_duration = Histogram(
            "sluice_inference_request_duration_seconds",
            "Inference duration through completion (seconds).",
            ["streaming", "operation"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.inference_ttft = Histogram(
            "sluice_inference_time_to_first_token_seconds",
            "Seconds from inference start to the first generated content event.",
            buckets=TTFT_BUCKETS,
            registry=self.registry,
        )
        self.inference_prompt_tokens = Counter(
            "sluice_inference_prompt_tokens_total",
            "Authoritative prompt tokens reported by the runtime.",
            registry=self.registry,
        )
        self.inference_completion_tokens = Counter(
            "sluice_inference_completion_tokens_total",
            "Authoritative completion tokens reported by the runtime.",
            registry=self.registry,
        )
        self.inference_tokens_per_second = Histogram(
            "sluice_inference_generated_tokens_per_second",
            "Per-request completion tokens divided by generation time "
            "(completion time minus TTFT when available; otherwise full request).",
            buckets=TOKENS_PER_SECOND_BUCKETS,
            registry=self.registry,
        )
        self.inference_in_flight = Gauge(
            "sluice_inference_requests_in_flight",
            "Inference requests currently being served.",
            registry=self.registry,
        )
        self.inference_stream_interruptions = Counter(
            "sluice_inference_stream_interruptions_total",
            "Streaming responses interrupted by the client.",
            registry=self.registry,
        )
        self.inference_usage_unavailable = Counter(
            "sluice_inference_usage_unavailable_total",
            "Inference responses without authoritative token counts.",
            ["status"],
            registry=self.registry,
        )

        self.accounting_created = Counter(
            "sluice_accounting_events_created_total",
            "Usage events built by the router.",
            registry=self.registry,
        )
        self.accounting_enqueued = Counter(
            "sluice_accounting_events_enqueued_total",
            "Usage events accepted into the delivery queue.",
            registry=self.registry,
        )
        self.accounting_delivered = Counter(
            "sluice_accounting_events_delivered_total",
            "Usage events accepted by the control plane.",
            ["result"],
            registry=self.registry,
        )
        self.accounting_attempts = Counter(
            "sluice_accounting_delivery_attempts_total",
            "Delivery attempts, including retries.",
            registry=self.registry,
        )
        self.accounting_retries = Counter(
            "sluice_accounting_retries_total",
            "Retried delivery attempts.",
            registry=self.registry,
        )
        self.accounting_dropped = Counter(
            "sluice_accounting_events_dropped_total",
            "Usage events never delivered.",
            ["reason"],
            registry=self.registry,
        )
        self.accounting_failures = Counter(
            "sluice_accounting_delivery_failures_total",
            "Accounting delivery failures by reason.",
            ["reason"],
            registry=self.registry,
        )
        self.accounting_queue_depth = Gauge(
            "sluice_accounting_queue_depth",
            "Usage events waiting for delivery (excludes the event in flight).",
            registry=self.registry,
        )
        self.accounting_queue_capacity = Gauge(
            "sluice_accounting_queue_capacity",
            "Configured usage event queue capacity.",
            registry=self.registry,
        )
        self.routing_requests = Counter(
            "sluice_routing_requests_total",
            "Logical inference requests by routing outcome.",
            ["outcome"],
            registry=self.registry,
        )
        self.routing_selection_failures = Counter(
            "sluice_routing_selection_failures_total",
            "Requests that could not be assigned a worker.",
            ["reason"],
            registry=self.registry,
        )
        self.routing_snapshot_refresh = Counter(
            "sluice_routing_snapshot_refresh_total",
            "Routing snapshot refresh attempts by outcome.",
            ["outcome"],
            registry=self.registry,
        )
        self.routing_snapshot_refresh_duration = Histogram(
            "sluice_routing_snapshot_refresh_duration_seconds",
            "Routing snapshot refresh duration (seconds).",
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
            registry=self.registry,
        )
        self.routing_snapshot_age = Gauge(
            "sluice_routing_snapshot_age_seconds",
            "Age of the current routing snapshot.",
            registry=self.registry,
        )
        self.routing_snapshot_generated = Gauge(
            "sluice_routing_snapshot_generated_timestamp_seconds",
            "Generation timestamp of the current routing snapshot.",
            registry=self.registry,
        )
        self.routing_eligible_deployments = Gauge(
            "sluice_routing_eligible_deployments",
            "Deployments eligible for routing in the current snapshot.",
            registry=self.registry,
        )
        self.routing_upstream_attempts = Counter(
            "sluice_routing_upstream_attempts_total",
            "Upstream inference attempts by result.",
            ["result"],
            registry=self.registry,
        )
        self.routing_retries = Counter(
            "sluice_routing_retries_total",
            "Additional upstream attempts after a retryable failure.",
            registry=self.registry,
        )
        self.routing_cooldown_workers = Gauge(
            "sluice_routing_cooldown_workers",
            "Deployments temporarily avoided after a failure.",
            registry=self.registry,
        )
        self.accounting_delivery_duration = Histogram(
            "sluice_accounting_delivery_duration_seconds",
            "Duration of one accounting delivery attempt.",
            buckets=DELIVERY_BUCKETS,
            registry=self.registry,
        )

    @contextmanager
    def upstream(self, endpoint: str = UPSTREAM_ENDPOINT):
        started = time.monotonic()
        self.upstream_requests.labels(endpoint=endpoint).inc()
        try:
            yield
        finally:
            self.upstream_request_duration.labels(endpoint=endpoint).observe(
                time.monotonic() - started
            )

    def bind_accounting_queue(self, sink) -> None:
        queue = getattr(sink, "queue", None)
        if queue is None:
            self.accounting_queue_depth.set_function(lambda: 0)
            self.accounting_queue_capacity.set_function(lambda: 0)
            return
        self.accounting_queue_depth.set_function(queue.qsize)
        self.accounting_queue_capacity.set_function(lambda: queue.maxsize)

    def bind_routing(self, table) -> None:
        self.routing_snapshot_age.set_function(lambda: table.age() or 0)
        self.routing_snapshot_generated.set_function(
            lambda: (
                table.snapshot.generated_at.timestamp()
                if table.snapshot is not None
                else 0
            )
        )
        self.routing_eligible_deployments.set_function(
            lambda: (
                table.snapshot.eligible_deployments if table.snapshot is not None else 0
            )
        )
        self.routing_cooldown_workers.set_function(table.cooling_workers)

    def render(self) -> bytes:
        return generate_latest(self.registry)

    @staticmethod
    def content_type() -> str:
        return CONTENT_TYPE_LATEST


__all__ = [
    "CHAT_ROUTE",
    "MODELS_ROUTE",
    "UPSTREAM_ENDPOINT",
    "InferenceTracker",
    "RouterMetrics",
    "RouterMetricsMiddleware",
]
