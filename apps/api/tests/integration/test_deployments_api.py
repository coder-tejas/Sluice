"""Deployment HTTP surface over real PostgreSQL with a fake runtime."""

import uuid

import pytest

from app.api.v1.deployments import get_runtimes
from app.main import app
from app.runtime import RuntimeRegistry, WorkerHealth
from tests.fakes import FakeRuntime


@pytest.fixture
def runtime():
    fake = FakeRuntime()
    app.dependency_overrides[get_runtimes] = lambda: RuntimeRegistry([fake])
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_runtimes, None)


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _create_target(client, prefix: str) -> tuple[str, int]:
    slug = _slug(prefix)
    created = client.post(
        "/v1/models",
        json={"name": slug, "slug": slug, "model_type": "llm"},
    )
    assert created.status_code == 201, created.text
    version = client.post(
        f"/v1/models/{slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_uri": "s3://sluice/test/1.0.0/model.gguf",
        },
    )
    assert version.status_code == 201, version.text
    return slug, version.json()["id"]


def _payload(version_id: int, name: str, **overrides) -> dict:
    body = {
        "name": name,
        "model_version_id": version_id,
        "runtime": "llama_cpp_external",
        "worker_endpoint": "http://worker:8080",
    }
    body.update(overrides)
    return body


def test_deployment_lifecycle(client, runtime):
    slug, version_id = _create_target(client, "dep-api")
    name = _slug("deploy")
    try:
        created = client.post("/v1/deployments", json=_payload(version_id, name))
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["observed_state"] == "pending"
        assert body["desired_state"] == "stopped"
        deployment_id = body["id"]

        duplicate = client.post("/v1/deployments", json=_payload(version_id, name))
        assert duplicate.status_code == 409

        listed = client.get(f"/v1/deployments?model_version_id={version_id}")
        assert listed.status_code == 200
        assert [d["id"] for d in listed.json()] == [deployment_id]

        filtered = client.get("/v1/deployments?observed_state=pending")
        assert deployment_id in [d["id"] for d in filtered.json()]

        read = client.get(f"/v1/deployments/{deployment_id}")
        assert read.status_code == 200
        assert read.json() == body

        status = client.get(f"/v1/deployments/{deployment_id}/status")
        assert status.status_code == 200
        assert status.json()["worker_healthy"] is True
        assert status.json()["observed_state"] == "pending"

        started = client.post(f"/v1/deployments/{deployment_id}/start")
        assert started.status_code == 200, started.text
        assert started.json()["observed_state"] == "ready"
        assert started.json()["desired_state"] == "ready"
        assert started.json()["last_health_check_at"] is not None
        assert runtime.starts

        # Repeated start is idempotent.
        again = client.post(f"/v1/deployments/{deployment_id}/start")
        assert again.status_code == 200
        assert again.json()["observed_state"] == "ready"

        blocked = client.delete(f"/v1/deployments/{deployment_id}")
        assert blocked.status_code == 409

        stopped = client.post(f"/v1/deployments/{deployment_id}/stop")
        assert stopped.status_code == 200
        assert stopped.json()["observed_state"] == "stopped"
        assert stopped.json()["desired_state"] == "stopped"
        assert runtime.stops

        # Repeated stop is idempotent.
        assert client.post(f"/v1/deployments/{deployment_id}/stop").status_code == 200
        assert client.delete(f"/v1/deployments/{deployment_id}").status_code == 204
        assert client.get(f"/v1/deployments/{deployment_id}").status_code == 404

        # The model is deletable once no deployment references it.
        assert client.delete(f"/v1/models/{slug}").status_code == 204
    finally:
        client.delete(f"/v1/models/{slug}")


def test_runtime_catalog_and_compatibility_rejection(client, runtime):
    catalog = client.get("/v1/runtimes")
    assert catalog.status_code == 200
    entries = {item["name"]: item for item in catalog.json()}
    llama = entries["llama_cpp_external"]
    assert llama["artifact_formats"] == ["gguf"]
    assert "text-generation" in llama["tasks"]
    assert llama["hardware"] == ["cpu"]

    slug = _slug("incompatible")
    assert (
        client.post(
            "/v1/models",
            json={"name": slug, "slug": slug, "model_type": "llm"},
        ).status_code
        == 201
    )
    onnx = client.post(
        f"/v1/models/{slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_uri": "s3://bucket/model.onnx",
        },
    )
    rejected = client.post(
        "/v1/deployments",
        json=_payload(onnx.json()["id"], _slug("bad-format")),
    )
    assert rejected.status_code == 422
    assert "artifact format" in rejected.text

    embed_slug = _slug("embed-task")
    assert (
        client.post(
            "/v1/models",
            json={
                "name": embed_slug,
                "slug": embed_slug,
                "model_type": "embedding",
            },
        ).status_code
        == 201
    )
    embed_version = client.post(
        f"/v1/models/{embed_slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_uri": "s3://bucket/embed.gguf",
        },
    )
    chat_only = client.post(
        "/v1/deployments",
        json=_payload(embed_version.json()["id"], _slug("bad-task")),
    )
    assert chat_only.status_code == 422
    assert "requires deployment capabilities" in chat_only.text


def test_unhealthy_worker_start_fails_and_recovers(client, runtime):
    slug, version_id = _create_target(client, "dep-fail")
    name = _slug("failing")
    try:
        created = client.post("/v1/deployments", json=_payload(version_id, name))
        deployment_id = created.json()["id"]

        runtime.health = WorkerHealth(False, "worker is still loading the model")
        failed = client.post(f"/v1/deployments/{deployment_id}/start")
        assert failed.status_code == 502
        assert "loading" in failed.json()["error"]["message"]

        state = client.get(f"/v1/deployments/{deployment_id}").json()
        assert state["observed_state"] == "failed"
        assert state["failure_reason"] == "worker is still loading the model"

        # A failed deployment cannot be stopped, but can be retried or deleted.
        assert client.post(f"/v1/deployments/{deployment_id}/stop").status_code == 409

        runtime.health = WorkerHealth(True)
        recovered = client.post(f"/v1/deployments/{deployment_id}/start")
        assert recovered.status_code == 200
        assert recovered.json()["observed_state"] == "ready"
        assert recovered.json()["failure_reason"] is None

        assert client.post(f"/v1/deployments/{deployment_id}/stop").status_code == 200
        assert client.delete(f"/v1/deployments/{deployment_id}").status_code == 204
    finally:
        client.delete(f"/v1/models/{slug}")


def test_status_reconciles_ready_when_worker_goes_down(client, runtime):
    slug, version_id = _create_target(client, "dep-status")
    name = _slug("status")
    try:
        created = client.post("/v1/deployments", json=_payload(version_id, name))
        deployment_id = created.json()["id"]
        assert client.post(f"/v1/deployments/{deployment_id}/start").status_code == 200

        runtime.health = WorkerHealth(False, "worker unreachable: ConnectError")
        status = client.get(f"/v1/deployments/{deployment_id}/status")
        assert status.status_code == 200
        assert status.json()["worker_healthy"] is False
        assert "unreachable" in status.json()["health_error"]
        assert status.json()["observed_state"] == "failed"

        persisted = client.get(f"/v1/deployments/{deployment_id}").json()
        assert persisted["observed_state"] == "failed"
        assert persisted["failure_reason"] == "worker unreachable: ConnectError"

        assert client.delete(f"/v1/deployments/{deployment_id}").status_code == 204
    finally:
        client.delete(f"/v1/models/{slug}")


def test_o4_deletion_conflicts_are_409(client, runtime):
    slug, version_id = _create_target(client, "dep-o4")
    name = _slug("in-use")
    try:
        created = client.post("/v1/deployments", json=_payload(version_id, name))
        deployment_id = created.json()["id"]

        version_delete = client.delete(f"/v1/models/{slug}/versions/1.0.0")
        assert version_delete.status_code == 409
        assert "deployments" in version_delete.json()["error"]["message"]

        model_delete = client.delete(f"/v1/models/{slug}")
        assert model_delete.status_code == 409
        assert "deployments" in model_delete.json()["error"]["message"]

        assert client.get(f"/v1/models/{slug}").status_code == 200
        assert client.get(f"/v1/models/{slug}/versions/1.0.0").status_code == 200

        assert client.delete(f"/v1/deployments/{deployment_id}").status_code == 204
        assert client.delete(f"/v1/models/{slug}").status_code == 204
    finally:
        client.delete(f"/v1/models/{slug}")


def test_deployment_validation(client, runtime):
    slug, version_id = _create_target(client, "dep-val")
    name = _slug("validated")
    try:
        assert (
            client.post(
                "/v1/deployments",
                json=_payload(version_id, name, runtime="tensorrt"),
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/deployments",
                json=_payload(version_id, name, worker_endpoint="worker:8080"),
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/deployments",
                json=_payload(999_999, name),
            ).status_code
            == 404
        )
        assert (
            client.post("/v1/deployments", json=_payload(version_id, " ")).status_code
            == 422
        )
        assert client.get("/v1/deployments?observed_state=bogus").status_code == 422
        assert client.get("/v1/deployments?limit=0").status_code == 422
        assert client.get("/v1/deployments/999999").status_code == 404
        assert client.get("/v1/deployments/999999/status").status_code == 404
        assert client.post("/v1/deployments/999999/start").status_code == 404
        assert client.post("/v1/deployments/999999/stop").status_code == 404
        assert client.delete("/v1/deployments/999999").status_code == 404
    finally:
        client.delete(f"/v1/models/{slug}")
