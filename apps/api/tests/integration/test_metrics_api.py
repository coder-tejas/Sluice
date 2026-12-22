"""Control-plane /metrics behavior and instrumentation over real PostgreSQL."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from prometheus_client.parser import text_string_to_metric_families

import app.api.v1.health as health_module
from app.api.v1.deployments import get_runtimes
from app.core.metrics import METRICS
from app.main import app
from app.runtime import RuntimeRegistry
from tests.fakes import FakeRuntime

TOKEN = {"X-Internal-Token": "test-internal-token"}


def value(name: str, labels: dict | None = None) -> float:
    return METRICS.registry.get_sample_value(name, labels or {}) or 0.0


def _event(**overrides) -> dict:
    now = datetime.now(UTC)
    body = {
        "request_id": f"req-{uuid.uuid4().hex}",
        "requested_model": f"model-{uuid.uuid4().hex[:8]}",
        "usage_status": "complete",
        "streaming": False,
        "outcome": "success",
        "status_code": 200,
        "prompt_tokens": 3,
        "completion_tokens": 2,
        "total_tokens": 5,
        "started_at": now.isoformat(),
        "completed_at": (now + timedelta(milliseconds=10)).isoformat(),
        "duration_ms": 10,
    }
    body.update(overrides)
    return body


@pytest.fixture
def runtime():
    fake = FakeRuntime()
    app.dependency_overrides[get_runtimes] = lambda: RuntimeRegistry([fake])
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_runtimes, None)


def _target(client, prefix: str) -> tuple[str, int]:
    slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
    assert (
        client.post(
            "/v1/models",
            json={"name": slug, "slug": slug, "model_type": "llm"},
        ).status_code
        == 201
    )
    version = client.post(
        f"/v1/models/{slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_uri": "s3://sluice/test/1.0.0/model.gguf",
        },
    )
    return slug, version.json()["id"]


def _deployment_payload(version_id: int, prefix: str) -> dict:
    return {
        "name": f"{prefix}-{uuid.uuid4().hex[:8]}",
        "model_version_id": version_id,
        "runtime": "llama_cpp_external",
        "worker_endpoint": "http://worker:8080",
    }


def test_metrics_endpoint_is_valid_exposition(client):
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    families = list(text_string_to_metric_families(response.text))
    names = {family.name for family in families}
    assert "sluice_api_http_requests" in names
    assert "sluice_usage_events_received" in names
    assert "sluice_deployment_operations" in names


def test_requests_use_route_templates_not_raw_paths(client):
    before = value(
        "sluice_api_http_requests_total",
        {"method": "GET", "route": "/v1/models/{slug}", "status": "404"},
    )

    response = client.get(f"/v1/models/does-not-exist-{uuid.uuid4().hex}")

    assert response.status_code == 404
    after = value(
        "sluice_api_http_requests_total",
        {"method": "GET", "route": "/v1/models/{slug}", "status": "404"},
    )
    assert after == before + 1
    assert "does-not-exist" not in METRICS.render().decode()
    assert value("sluice_api_http_requests_in_flight") == 0


def test_validation_errors_are_counted(client):
    before = value("sluice_api_errors_total", {"type": "validation"})

    assert (
        client.post("/v1/models", json={"name": "", "model_type": "llm"}).status_code
        == 422
    )

    assert value("sluice_api_errors_total", {"type": "validation"}) == before + 1


def test_usage_ingestion_metrics(client):
    event = _event()
    persisted_before = value("sluice_usage_events_persisted_total")
    duplicate_before = value("sluice_usage_events_duplicate_total")
    received_before = value("sluice_usage_events_received_total")

    assert client.post("/v1/usage/events", json=event, headers=TOKEN).status_code == 201
    assert client.post("/v1/usage/events", json=event, headers=TOKEN).status_code == 200

    assert value("sluice_usage_events_persisted_total") == persisted_before + 1
    assert value("sluice_usage_events_duplicate_total") == duplicate_before + 1
    assert value("sluice_usage_events_received_total") == received_before + 2
    assert value("sluice_usage_ingestion_duration_seconds_count") >= 2

    conflict_before = value("sluice_usage_events_conflict_total")
    conflicting = dict(event, total_tokens=6, completion_tokens=3)
    assert (
        client.post("/v1/usage/events", json=conflicting, headers=TOKEN).status_code
        == 409
    )
    assert value("sluice_usage_events_conflict_total") == conflict_before + 1


def test_usage_rejections_are_counted_by_reason(client):
    before = value("sluice_usage_events_rejected_total", {"reason": "validation"})
    assert (
        client.post(
            "/v1/usage/events", json=_event(total_tokens=99), headers=TOKEN
        ).status_code
        == 422
    )
    assert (
        value("sluice_usage_events_rejected_total", {"reason": "validation"})
        == before + 1
    )

    unauthorized_before = value(
        "sluice_usage_events_rejected_total", {"reason": "unauthorized"}
    )
    assert client.post("/v1/usage/events", json=_event()).status_code == 401
    assert (
        value("sluice_usage_events_rejected_total", {"reason": "unauthorized"})
        == unauthorized_before + 1
    )


def test_deployment_metrics(client, runtime):
    slug, version_id = _target(client, "metrics-dep")
    payload = _deployment_payload(version_id, "metrics")
    ops_before = value(
        "sluice_deployment_operations_total",
        {"operation": "create", "outcome": "success"},
    )
    transitions_before = value(
        "sluice_deployment_state_transitions_total",
        {"from_state": "none", "to_state": "pending"},
    )

    created = client.post("/v1/deployments", json=payload)
    assert created.status_code == 201
    deployment_id = created.json()["id"]

    assert (
        value(
            "sluice_deployment_operations_total",
            {"operation": "create", "outcome": "success"},
        )
        == ops_before + 1
    )
    assert (
        value(
            "sluice_deployment_state_transitions_total",
            {"from_state": "none", "to_state": "pending"},
        )
        == transitions_before + 1
    )

    assert client.post(f"/v1/deployments/{deployment_id}/start").status_code == 200
    assert (
        value(
            "sluice_deployment_state_transitions_total",
            {"from_state": "pending", "to_state": "starting"},
        )
        >= 1
    )
    assert (
        value(
            "sluice_deployment_state_transitions_total",
            {"from_state": "starting", "to_state": "ready"},
        )
        >= 1
    )
    assert (
        value(
            "sluice_deployment_health_checks_total",
            {"runtime": "llama_cpp_external", "outcome": "healthy"},
        )
        >= 1
    )
    assert (
        value(
            "sluice_deployment_health_check_duration_seconds_count",
            {"runtime": "llama_cpp_external"},
        )
        >= 1
    )

    assert client.post(f"/v1/deployments/{deployment_id}/stop").status_code == 200
    assert (
        value(
            "sluice_deployment_state_transitions_total",
            {"from_state": "ready", "to_state": "stopping"},
        )
        >= 1
    )
    assert (
        value(
            "sluice_deployment_state_transitions_total",
            {"from_state": "stopping", "to_state": "stopped"},
        )
        >= 1
    )
    assert client.delete(f"/v1/deployments/{deployment_id}").status_code == 204
    client.delete(f"/v1/models/{slug}")


def test_failed_deployment_start_is_counted(client, runtime):
    slug, version_id = _target(client, "metrics-fail")
    payload = _deployment_payload(version_id, "metrics-fail")
    created = client.post("/v1/deployments", json=payload)
    deployment_id = created.json()["id"]

    from app.runtime import WorkerHealth

    runtime.health = WorkerHealth(False, "worker unreachable")
    failed_before = value(
        "sluice_deployment_operations_total",
        {"operation": "start", "outcome": "error"},
    )
    failure_before = value(
        "sluice_deployment_health_check_failures_total",
        {"runtime": "llama_cpp_external"},
    )

    assert client.post(f"/v1/deployments/{deployment_id}/start").status_code == 502

    assert (
        value(
            "sluice_deployment_operations_total",
            {"operation": "start", "outcome": "error"},
        )
        == failed_before + 1
    )
    assert (
        value(
            "sluice_deployment_health_check_failures_total",
            {"runtime": "llama_cpp_external"},
        )
        == failure_before + 1
    )
    assert (
        value(
            "sluice_deployment_state_transitions_total",
            {"from_state": "starting", "to_state": "failed"},
        )
        >= 1
    )
    client.delete(f"/v1/deployments/{deployment_id}")
    client.delete(f"/v1/models/{slug}")


def test_database_failure_is_counted(client, monkeypatch):
    async def boom():
        raise RuntimeError("database down")

    monkeypatch.setattr(health_module, "check_async_connection", boom)
    before = value("sluice_api_database_errors_total", {"operation": "health_check"})

    response = client.get("/v1/health/ready")

    assert response.status_code == 503
    assert (
        value("sluice_api_database_errors_total", {"operation": "health_check"})
        == before + 1
    )
    assert (
        value(
            "sluice_api_database_operation_duration_seconds_count",
            {"operation": "health_check"},
        )
        >= 1
    )
