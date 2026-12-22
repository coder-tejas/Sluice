"""Usage ledger ingestion and query API over real PostgreSQL."""

import uuid
from datetime import UTC, datetime, timedelta

from app.main import app  # noqa: F401  (ensures routes registered)

TOKEN = {"X-Internal-Token": "test-internal-token"}


def _request_id(prefix: str = "req") -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _event(**overrides) -> dict:
    now = datetime.now(UTC)
    body = {
        "request_id": _request_id(),
        "requested_model": "qwen2.5-0.5b-instruct",
        "usage_status": "complete",
        "streaming": False,
        "outcome": "success",
        "status_code": 200,
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
        "started_at": now.isoformat(),
        "completed_at": (now + timedelta(milliseconds=120)).isoformat(),
        "duration_ms": 120,
    }
    body.update(overrides)
    return body


def test_ingest_is_idempotent(client):
    event = _event(requested_model=_request_id("model"))
    created = client.post("/v1/usage/events", json=event, headers=TOKEN)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["duplicate"] is False
    assert body["record"]["total_tokens"] == 15
    assert body["record"]["usage_status"] == "complete"

    again = client.post("/v1/usage/events", json=event, headers=TOKEN)
    assert again.status_code == 200
    assert again.json()["duplicate"] is True
    assert again.json()["record"]["id"] == body["record"]["id"]


def test_conflicting_duplicate_is_rejected(client):
    event = _event(requested_model=_request_id("conflict"))
    assert client.post("/v1/usage/events", json=event, headers=TOKEN).status_code == 201

    changed = dict(event, total_tokens=16, completion_tokens=6)
    response = client.post("/v1/usage/events", json=changed, headers=TOKEN)
    assert response.status_code == 409
    assert "conflict" in response.json()["error"]["message"]


def test_ingestion_requires_internal_token(client):
    event = _event()
    assert client.post("/v1/usage/events", json=event).status_code == 401
    assert (
        client.post(
            "/v1/usage/events", json=event, headers={"X-Internal-Token": "wrong"}
        ).status_code
        == 401
    )


def test_ingestion_validation(client):
    assert (
        client.post(
            "/v1/usage/events",
            json=_event(total_tokens=99),
            headers=TOKEN,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/usage/events",
            json=_event(
                usage_status="incomplete",
                prompt_tokens=None,
                completion_tokens=None,
                total_tokens=None,
                outcome="client_disconnect",
            ),
            headers=TOKEN,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/v1/usage/events",
            json=_event(usage_status="incomplete", prompt_tokens=4),
            headers=TOKEN,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/usage/events",
            json=_event(prompt_tokens=-1),
            headers=TOKEN,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/usage/events",
            json=_event(duration_ms=-5),
            headers=TOKEN,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/usage/events",
            json=_event(completed_at="2000-01-01T00:00:00Z"),
            headers=TOKEN,
        ).status_code
        == 422
    )


def test_unknown_attribution_is_dropped_not_fabricated(client):
    event = _event(deployment_id=999_999, requested_model=_request_id("orphan"))
    response = client.post("/v1/usage/events", json=event, headers=TOKEN)
    assert response.status_code == 201, response.text
    assert response.json()["record"]["deployment_id"] is None


def test_filters_pagination_and_summary(client):
    model = _request_id("model")
    base = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

    records = [
        _event(
            requested_model=model,
            started_at=(base + timedelta(minutes=1)).isoformat(),
            completed_at=(base + timedelta(minutes=1, milliseconds=100)).isoformat(),
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
        ),
        _event(
            requested_model=model,
            streaming=True,
            outcome="client_disconnect",
            status_code=200,
            usage_status="incomplete",
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            started_at=(base + timedelta(minutes=2)).isoformat(),
            completed_at=(base + timedelta(minutes=2, milliseconds=80)).isoformat(),
        ),
        _event(
            requested_model=model,
            outcome="upstream_error",
            status_code=502,
            usage_status="unavailable",
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            started_at=(base + timedelta(minutes=3)).isoformat(),
            completed_at=(base + timedelta(minutes=3, milliseconds=20)).isoformat(),
        ),
    ]
    for record in records:
        assert (
            client.post("/v1/usage/events", json=record, headers=TOKEN).status_code
            == 201
        )

    listed = client.get(f"/v1/usage/records?model={model}")
    assert listed.status_code == 200
    assert len(listed.json()) == 3

    paged = client.get(f"/v1/usage/records?model={model}&limit=1&offset=1")
    assert [r["request_id"] for r in paged.json()] == [records[1]["request_id"]]

    failed = client.get(f"/v1/usage/records?model={model}&outcome=upstream_error")
    assert len(failed.json()) == 1
    assert failed.json()[0]["request_id"] == records[2]["request_id"]

    window = client.get(
        "/v1/usage/records",
        params={
            "model": model,
            "start": (base + timedelta(minutes=1, seconds=30)).isoformat(),
            "end": (base + timedelta(minutes=2, seconds=30)).isoformat(),
        },
    )
    assert [r["request_id"] for r in window.json()] == [records[1]["request_id"]]

    summary = client.get(f"/v1/usage/summary?model={model}")
    assert summary.status_code == 200
    body = summary.json()
    assert body["request_count"] == 3
    assert body["success_count"] == 1
    assert body["failed_count"] == 2
    assert body["streaming_count"] == 1
    assert body["complete_count"] == 1
    assert body["incomplete_count"] == 1
    assert body["unavailable_count"] == 1
    assert body["prompt_tokens"] == 10
    assert body["completion_tokens"] == 5
    assert body["total_tokens"] == 15
    assert body["start"] is None and body["end"] is None

    empty = client.get(f"/v1/usage/summary?model={_request_id('none')}")
    assert empty.status_code == 200
    assert empty.json()["request_count"] == 0
    assert empty.json()["prompt_tokens"] == 0
    assert empty.json()["complete_count"] == 0


def test_summary_for_zero_token_success(client):
    model = _request_id("zero")
    event = _event(
        requested_model=model,
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
    )
    assert client.post("/v1/usage/events", json=event, headers=TOKEN).status_code == 201

    summary = client.get(f"/v1/usage/summary?model={model}").json()
    assert summary["request_count"] == 1
    assert summary["complete_count"] == 1
    assert summary["total_tokens"] == 0


def test_time_range_validation(client):
    now = datetime.now(UTC)
    response = client.get(
        "/v1/usage/summary",
        params={
            "start": now.isoformat(),
            "end": (now - timedelta(hours=1)).isoformat(),
        },
    )
    assert response.status_code == 422


def test_usage_preserved_when_attribution_is_deleted(client):
    suffix = uuid.uuid4().hex[:8]
    slug = f"usage-model-{suffix}"
    created_model = client.post(
        "/v1/models",
        json={"name": slug, "slug": slug, "model_type": "llm"},
    )
    assert created_model.status_code == 201
    version = client.post(
        f"/v1/models/{slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_uri": "s3://sluice/usage/1.0.0/model.gguf",
        },
    )
    version_id = version.json()["id"]
    deployment = client.post(
        "/v1/deployments",
        json={
            "name": f"usage-dep-{suffix}",
            "model_version_id": version_id,
            "runtime": "llama_cpp_external",
            "worker_endpoint": "http://worker:8080",
        },
    )
    deployment_id = deployment.json()["id"]

    model_name = _request_id("attributed")
    event = _event(
        requested_model=model_name,
        model_version_id=version_id,
        deployment_id=deployment_id,
    )
    ingested = client.post("/v1/usage/events", json=event, headers=TOKEN)
    assert ingested.status_code == 201, ingested.text
    record_id = ingested.json()["record"]["id"]

    assert client.delete(f"/v1/deployments/{deployment_id}").status_code == 204
    preserved = client.get(f"/v1/usage/records?model={model_name}").json()[0]
    assert preserved["id"] == record_id
    assert preserved["deployment_id"] is None
    assert preserved["model_version_id"] == version_id
    assert preserved["total_tokens"] == 15

    assert client.delete(f"/v1/models/{slug}").status_code == 204
    after_model = client.get(f"/v1/usage/records?model={model_name}").json()[0]
    assert after_model["model_version_id"] is None
    assert after_model["total_tokens"] == 15
