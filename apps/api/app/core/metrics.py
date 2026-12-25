"""Prometheus instrumentation owned by the control-plane API.

The API is a single process, so one module-level registry is sufficient. No
metric carries user input: HTTP labels use route templates, database labels use
fixed operation names, and deployment labels use bounded operation/state/
outcome values, never ids or endpoints.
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
    0.001,
    0.0025,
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
)
DB_BUCKETS = (0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 5.0)


class ApiMetrics:
    def __init__(self, registry: CollectorRegistry | None = None):
        self.registry = registry or CollectorRegistry()
        r = self.registry

        self.http_requests = Counter(
            "sluice_api_http_requests_total",
            "HTTP requests handled by the control plane.",
            ["method", "route", "status"],
            registry=r,
        )
        self.http_request_duration = Histogram(
            "sluice_api_http_request_duration_seconds",
            "Control-plane request duration (seconds).",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.http_in_flight = Gauge(
            "sluice_api_http_requests_in_flight",
            "Control-plane requests currently being served.",
            registry=r,
        )
        self.errors = Counter(
            "sluice_api_errors_total",
            "Errors raised while serving API requests.",
            ["type"],
            registry=r,
        )
        self.db_duration = Histogram(
            "sluice_api_database_operation_duration_seconds",
            "Duration of explicitly instrumented database operations.",
            ["operation"],
            buckets=DB_BUCKETS,
            registry=r,
        )
        self.db_errors = Counter(
            "sluice_api_database_errors_total",
            "Failures of explicitly instrumented database operations.",
            ["operation"],
            registry=r,
        )

        self.usage_received = Counter(
            "sluice_usage_events_received_total",
            "Usage events that reached the ingestion handler.",
            registry=r,
        )
        self.usage_persisted = Counter(
            "sluice_usage_events_persisted_total",
            "Usage events committed by ingestion.",
            registry=r,
        )
        self.usage_duplicate = Counter(
            "sluice_usage_events_duplicate_total",
            "Identical usage retries acknowledged as duplicates.",
            registry=r,
        )
        self.usage_conflict = Counter(
            "sluice_usage_events_conflict_total",
            "Conflicting usage events rejected.",
            registry=r,
        )
        self.usage_rejected = Counter(
            "sluice_usage_events_rejected_total",
            "Usage ingestions rejected before persistence.",
            ["reason"],
            registry=r,
        )
        self.usage_ingestion_duration = Histogram(
            "sluice_usage_ingestion_duration_seconds",
            "Usage ingestion duration (seconds).",
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.usage_persistence_errors = Counter(
            "sluice_usage_persistence_errors_total",
            "Usage ingestion failures while persisting.",
            registry=r,
        )

        self.deployment_operations = Counter(
            "sluice_deployment_operations_total",
            "Deployment operations by operation and outcome.",
            ["operation", "outcome"],
            registry=r,
        )
        self.deployment_operation_duration = Histogram(
            "sluice_deployment_operation_duration_seconds",
            "Deployment operation duration (seconds).",
            ["operation"],
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.deployment_transitions = Counter(
            "sluice_deployment_state_transitions_total",
            "Observed deployment state transitions.",
            ["from_state", "to_state"],
            registry=r,
        )
        self.deployment_health_checks = Counter(
            "sluice_deployment_health_checks_total",
            "Worker health probes by outcome.",
            ["runtime", "outcome"],
            registry=r,
        )
        self.deployment_health_check_duration = Histogram(
            "sluice_deployment_health_check_duration_seconds",
            "Worker health probe duration (seconds).",
            ["runtime"],
            buckets=DB_BUCKETS,
            registry=r,
        )
        self.deployment_health_check_failures = Counter(
            "sluice_deployment_health_check_failures_total",
            "Worker health probes that did not report healthy.",
            ["runtime"],
            registry=r,
        )
        self.runtime_starts = Counter(
            "sluice_runtime_starts_total",
            "Managed runtime start attempts by runtime and outcome.",
            ["runtime", "outcome"],
            registry=r,
        )
        self.runtime_start_duration = Histogram(
            "sluice_runtime_start_duration_seconds",
            "Managed runtime startup including artifact materialization and model load.",
            ["runtime", "outcome"],
            buckets=LATENCY_BUCKETS + (120.0, 300.0, 600.0, 1200.0),
            registry=r,
        )

        self.artifact_upload_attempts = Counter(
            "sluice_artifact_upload_attempts_total",
            "Artifact upload sessions requested.",
            ["operation"],
            registry=r,
        )
        self.artifact_uploads_succeeded = Counter(
            "sluice_artifact_uploads_succeeded_total",
            "Artifact uploads completed and verified.",
            ["operation"],
            registry=r,
        )
        self.artifact_upload_failures = Counter(
            "sluice_artifact_upload_failures_total",
            "Artifact upload failures by bounded reason.",
            ["reason"],
            registry=r,
        )
        self.artifact_bytes_uploaded = Counter(
            "sluice_artifact_bytes_uploaded_total",
            "Verified artifact bytes by storage backend.",
            ["backend"],
            registry=r,
        )
        self.artifact_verification_duration = Histogram(
            "sluice_artifact_verification_duration_seconds",
            "Artifact completion and integrity verification duration.",
            buckets=LATENCY_BUCKETS + (120.0, 300.0, 600.0),
            registry=r,
        )
        self.artifact_storage_operations = Counter(
            "sluice_artifact_storage_operations_total",
            "Artifact storage operations by operation and outcome.",
            ["operation", "outcome"],
            registry=r,
        )
        self.artifact_storage_duration = Histogram(
            "sluice_artifact_storage_operation_duration_seconds",
            "Artifact storage operation duration.",
            ["operation"],
            buckets=LATENCY_BUCKETS + (120.0, 300.0, 600.0),
            registry=r,
        )
        self.artifact_quota_rejections = Counter(
            "sluice_artifact_quota_rejections_total",
            "Artifact requests rejected by configured limits.",
            ["reason"],
            registry=r,
        )
        self.artifact_deleted = Counter(
            "sluice_artifact_deleted_total",
            "Artifacts deleted by kind.",
            ["kind"],
            registry=r,
        )

    @contextmanager
    def db_operation(self, operation: str):
        started = time.monotonic()
        try:
            yield
        except Exception:
            self.db_errors.labels(operation=operation).inc()
            raise
        finally:
            self.db_duration.labels(operation=operation).observe(
                time.monotonic() - started
            )

    def render(self) -> bytes:
        return generate_latest(self.registry)

    @staticmethod
    def content_type() -> str:
        return CONTENT_TYPE_LATEST


REGISTRY = CollectorRegistry()
METRICS = ApiMetrics(REGISTRY)
