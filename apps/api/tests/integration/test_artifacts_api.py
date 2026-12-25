"""Artifact upload, integrity, registry integration, and deletion rules."""

import asyncio
import hashlib
import json
import os
import uuid
from datetime import UTC, datetime, timedelta

import boto3
import httpx
import pytest
from fastapi.testclient import TestClient
from testcontainers.core.container import DockerContainer

from app.core.config import get_settings
from app.main import app
from app.models.artifact import ArtifactUpload
from app.services.artifact import ArtifactConflictError, ArtifactService
from tests.integration.conftest import make_session_factory

S3_USER = "testminio"
S3_PASSWORD = "testminio123"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def s3_endpoint(tmp_path_factory):
    config = tmp_path_factory.mktemp("s3") / "s3.json"
    config.write_text(
        json.dumps(
            {
                "identities": [
                    {
                        "name": "test",
                        "credentials": [
                            {
                                "accessKey": S3_USER,
                                "secretKey": S3_PASSWORD,
                            }
                        ],
                        "actions": ["Admin", "Read", "Write"],
                    }
                ]
            }
        )
    )
    container = (
        DockerContainer("chrislusf/seaweedfs:latest")
        .with_exposed_ports(8333)
        .with_volume_mapping(str(config), "/etc/seaweedfs/s3.json", "ro")
        .with_command(
            "server -dir=/data -s3 -s3.port=8333 "
            "-s3.config=/etc/seaweedfs/s3.json -s3.autoCreateBucket"
        )
    )
    container.start()
    try:
        endpoint = f"http://localhost:{container.get_exposed_port(8333)}"
        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=S3_USER,
            aws_secret_access_key=S3_PASSWORD,
            region_name="us-east-1",
        )
        deadline = datetime.now(UTC) + timedelta(seconds=30)
        while True:
            try:
                client.create_bucket(Bucket="sluice-artifacts")
                break
            except Exception:
                if datetime.now(UTC) >= deadline:
                    raise
                import time

                time.sleep(0.5)
        yield endpoint
    finally:
        container.stop()


@pytest.fixture
def artifact_client(s3_endpoint, monkeypatch):
    values = {
        "SLUICE_ARTIFACT_BACKEND": "s3",
        "SLUICE_ARTIFACT_BUCKET": "sluice-artifacts",
        "SLUICE_ARTIFACT_S3_ENDPOINT": s3_endpoint,
        "SLUICE_ARTIFACT_S3_PUBLIC_ENDPOINT": s3_endpoint,
        "SLUICE_ARTIFACT_S3_ACCESS_KEY": S3_USER,
        "SLUICE_ARTIFACT_S3_SECRET_KEY": S3_PASSWORD,
        "SLUICE_ARTIFACT_PART_SIZE_BYTES": str(5 * 1024 * 1024),
        "SLUICE_ARTIFACT_MAX_SIZE_BYTES": str(20 * 1024 * 1024),
        "SLUICE_ARTIFACT_STORAGE_QUOTA_BYTES": str(100 * 1024 * 1024),
        "SLUICE_ARTIFACT_MAX_ACTIVE_UPLOADS": "50",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        get_settings.cache_clear()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _start_upload(client, **overrides):
    body = {
        "name": "model.gguf",
        "artifact_format": "gguf",
        "size_bytes": 11,
        "sha256": _sha(b"model-bytes"),
    }
    body.update(overrides)
    response = client.post("/v1/artifacts/uploads", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _put(url: str, data: bytes):
    response = httpx.put(url, content=data, timeout=30)
    assert response.status_code == 200, response.text
    return response


def _complete(client, upload_id: str, parts=None):
    return client.post(
        f"/v1/artifacts/uploads/{upload_id}/complete", json={"parts": parts}
    )


def _create_managed_version(client, artifact_id: int):
    slug = _slug("managed")
    model = client.post(
        "/v1/models",
        json={"name": slug, "slug": slug, "model_type": "llm"},
    )
    assert model.status_code == 201, model.text
    version = client.post(
        f"/v1/models/{slug}/versions",
        json={"version": "1.0.0", "runtime": "vllm", "artifact_id": artifact_id},
    )
    assert version.status_code == 201, version.text
    return slug, version.json()


def test_upload_verify_register_download_and_reference_rules(artifact_client):
    client = artifact_client
    data = b"model-bytes"
    upload = _start_upload(client)
    _put(upload["files"][0]["url"], data)

    completed = _complete(client, upload["upload_id"])
    assert completed.status_code == 200, completed.text
    artifact = completed.json()
    assert artifact["status"] == "ready"
    assert artifact["sha256"] == f"sha256:{_sha(data)}"
    assert artifact["size_bytes"] == len(data)

    slug, version = _create_managed_version(client, artifact["id"])
    assert version["artifact_id"] == artifact["id"]
    assert version["artifact_uri"] == f"artifact://{artifact['id']}"
    assert version["artifact_format"] == "gguf"
    assert version["artifact_checksum"] == f"sha256:{_sha(data)}"
    assert version["artifact_size_bytes"] == len(data)

    listed = client.get("/v1/artifacts?status=ready&limit=5")
    assert listed.status_code == 200
    assert artifact["id"] in [item["id"] for item in listed.json()]

    download = client.get(f"/v1/artifacts/{artifact['id']}/download")
    assert download.status_code == 200, download.text
    retrieved = httpx.get(download.json()["files"][0]["url"], timeout=30)
    assert retrieved.status_code == 200
    assert retrieved.content == data

    deployment = client.post(
        "/v1/deployments",
        json={
            "name": _slug("managed-dep"),
            "model_version_id": version["id"],
            "runtime": "llama_cpp_external",
            "worker_endpoint": "http://worker:8080",
        },
    )
    assert deployment.status_code == 201, deployment.text

    blocked = client.delete(f"/v1/artifacts/{artifact['id']}")
    assert blocked.status_code == 409
    assert "referenced" in blocked.text

    assert (
        client.delete(f"/v1/deployments/{deployment.json()['id']}").status_code == 204
    )
    assert client.delete(f"/v1/models/{slug}/versions/1.0.0").status_code == 204
    assert client.delete(f"/v1/artifacts/{artifact['id']}").status_code == 204
    assert client.get(f"/v1/artifacts/{artifact['id']}").status_code == 404
    assert client.delete(f"/v1/models/{slug}").status_code == 204


def test_checksum_mismatch_fails_and_artifact_cannot_be_used(artifact_client):
    client = artifact_client
    wrong = "0" * 64
    upload = _start_upload(client, sha256=wrong)
    _put(upload["files"][0]["url"], b"model-bytes")

    failed = _complete(client, upload["upload_id"])
    assert failed.status_code == 502, failed.text
    artifact = client.get(f"/v1/artifacts/{upload['artifact_id']}").json()
    assert artifact["status"] == "failed"
    assert "SHA-256" in artifact["failure_reason"]

    slug = _slug("failed-artifact")
    assert (
        client.post(
            "/v1/models",
            json={"name": slug, "slug": slug, "model_type": "llm"},
        ).status_code
        == 201
    )
    rejected = client.post(
        f"/v1/models/{slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_id": artifact["id"],
        },
    )
    assert rejected.status_code == 422
    assert "not ready" in rejected.text
    assert client.delete(f"/v1/artifacts/{artifact['id']}").status_code == 204
    assert client.delete(f"/v1/models/{slug}").status_code == 204


def test_duplicate_completion_is_idempotent(artifact_client):
    client = artifact_client
    upload = _start_upload(client)
    _put(upload["files"][0]["url"], b"model-bytes")
    first = _complete(client, upload["upload_id"])
    second = _complete(client, upload["upload_id"])
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert client.delete(f"/v1/artifacts/{first.json()['id']}").status_code == 204


def test_concurrent_completion_serializes(artifact_client):
    client = artifact_client
    upload = _start_upload(client)
    _put(upload["files"][0]["url"], b"model-bytes")
    db_url = os.environ["SLUICE_DATABASE_URL"]
    store = client.app.state.artifact_store
    settings = get_settings()

    async def complete_once():
        engine, factory = make_session_factory(db_url)
        try:
            async with factory() as session:
                return await ArtifactService(session, store, settings).complete_upload(
                    upload["upload_id"], None
                )
        finally:
            await engine.dispose()

    async def scenario():
        return await asyncio.gather(
            complete_once(), complete_once(), return_exceptions=True
        )

    results = run(scenario())
    successes = [r for r in results if not isinstance(r, Exception)]
    conflicts = [r for r in results if isinstance(r, ArtifactConflictError)]
    assert successes
    assert len(successes) + len(conflicts) == 2
    artifact = client.get(f"/v1/artifacts/{upload['artifact_id']}").json()
    assert artifact["status"] == "ready"
    assert client.delete(f"/v1/artifacts/{upload['artifact_id']}").status_code == 204


def test_multipart_upload_verifies_and_downloads(artifact_client):
    client = artifact_client
    data = b"m" * (6 * 1024 * 1024)
    upload = _start_upload(
        client,
        name="large.gguf",
        size_bytes=len(data),
        sha256=_sha(data),
        multipart=True,
    )
    parts = upload["files"][0]["parts"]
    assert len(parts) == 2
    part_size = 5 * 1024 * 1024
    completed_parts = []
    for part in parts:
        number = part["part_number"]
        chunk = data[(number - 1) * part_size : number * part_size]
        response = _put(part["url"], chunk)
        completed_parts.append(
            {"part_number": number, "etag": response.headers["etag"]}
        )

    completed = _complete(client, upload["upload_id"], completed_parts)
    assert completed.status_code == 200, completed.text
    artifact = completed.json()
    assert artifact["status"] == "ready"
    assert artifact["size_bytes"] == len(data)

    download = client.get(f"/v1/artifacts/{artifact['id']}/download").json()
    retrieved = httpx.get(download["files"][0]["url"], timeout=60)
    assert retrieved.status_code == 200
    assert hashlib.sha256(retrieved.content).hexdigest() == _sha(data)
    assert client.delete(f"/v1/artifacts/{artifact['id']}").status_code == 204


def test_bundle_manifest_upload_and_download(artifact_client):
    client = artifact_client
    files = {
        "config.json": b'{"arch":"demo"}',
        "weights/model.bin": b"weights-bytes",
    }
    upload = _start_upload(
        client,
        name="bundle-demo",
        artifact_format="safetensors",
        size_bytes=None,
        sha256=None,
        files=[
            {
                "path": path,
                "size_bytes": len(data),
                "sha256": _sha(data),
            }
            for path, data in files.items()
        ],
    )
    for item in upload["files"]:
        _put(item["url"], files[item["path"]])

    completed = _complete(client, upload["upload_id"])
    assert completed.status_code == 200, completed.text
    artifact = completed.json()
    assert artifact["kind"] == "bundle"
    assert artifact["sha256"] is None
    assert len(artifact["manifest"]) == 2

    download = client.get(f"/v1/artifacts/{artifact['id']}/download").json()
    by_path = {item["path"]: item["url"] for item in download["files"]}
    for path, data in files.items():
        response = httpx.get(by_path[path], timeout=30)
        assert response.content == data

    slug = _slug("bundle")
    assert (
        client.post(
            "/v1/models",
            json={"name": slug, "slug": slug, "model_type": "llm"},
        ).status_code
        == 201
    )
    version = client.post(
        f"/v1/models/{slug}/versions",
        json={"version": "1.0.0", "runtime": "vllm", "artifact_id": artifact["id"]},
    )
    assert version.status_code == 201, version.text
    rejected = client.post(
        "/v1/deployments",
        json={
            "name": _slug("bundle-dep"),
            "model_version_id": version.json()["id"],
            "runtime": "llama_cpp_external",
            "worker_endpoint": "http://worker:8080",
        },
    )
    assert rejected.status_code == 422
    assert "bundle" in rejected.text
    assert client.delete(f"/v1/models/{slug}/versions/1.0.0").status_code == 204
    assert client.delete(f"/v1/models/{slug}").status_code == 204
    assert client.delete(f"/v1/artifacts/{artifact['id']}").status_code == 204


def test_expired_upload_is_rejected_and_artifact_fails(artifact_client):
    client = artifact_client
    upload = _start_upload(client)
    db_url = os.environ["SLUICE_DATABASE_URL"]

    async def expire():
        engine, factory = make_session_factory(db_url)
        try:
            async with factory() as session:
                entry = await session.get(ArtifactUpload, upload["upload_id"])
                entry.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                await session.commit()
        finally:
            await engine.dispose()

    run(expire())
    response = _complete(client, upload["upload_id"])
    assert response.status_code == 410
    artifact = client.get(f"/v1/artifacts/{upload['artifact_id']}").json()
    assert artifact["status"] == "failed"
    assert "expired" in artifact["failure_reason"]
    assert client.delete(f"/v1/artifacts/{artifact['id']}").status_code == 204


def _clear_active_uploads():
    from sqlalchemy import update

    from app.models.artifact import Artifact, ArtifactUpload

    async def clear():
        engine, factory = make_session_factory(os.environ["SLUICE_DATABASE_URL"])
        try:
            async with factory() as session:
                await session.execute(
                    update(ArtifactUpload)
                    .where(ArtifactUpload.status == "active")
                    .values(status="expired")
                )
                await session.execute(
                    update(Artifact)
                    .where(Artifact.status.in_(("pending", "uploading", "verifying")))
                    .values(status="failed", failure_reason="test cleanup")
                )
                await session.commit()
        finally:
            await engine.dispose()

    run(clear())


def test_storage_quota_counts_reserved_artifacts(s3_endpoint, monkeypatch):
    from sqlalchemy import update

    from app.models.artifact import Artifact

    async def reset():
        engine, factory = make_session_factory(os.environ["SLUICE_DATABASE_URL"])
        try:
            async with factory() as session:
                await session.execute(
                    update(Artifact).values(
                        status="failed", failure_reason="quota test setup"
                    )
                )
                await session.commit()
        finally:
            await engine.dispose()

    run(reset())
    values = {
        "SLUICE_ARTIFACT_BACKEND": "s3",
        "SLUICE_ARTIFACT_BUCKET": "sluice-artifacts",
        "SLUICE_ARTIFACT_S3_ENDPOINT": s3_endpoint,
        "SLUICE_ARTIFACT_S3_PUBLIC_ENDPOINT": s3_endpoint,
        "SLUICE_ARTIFACT_S3_ACCESS_KEY": S3_USER,
        "SLUICE_ARTIFACT_S3_SECRET_KEY": S3_PASSWORD,
        "SLUICE_ARTIFACT_MAX_SIZE_BYTES": "100",
        "SLUICE_ARTIFACT_STORAGE_QUOTA_BYTES": "5",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            response = client.post(
                "/v1/artifacts/uploads",
                json={
                    "name": "quota.gguf",
                    "artifact_format": "gguf",
                    "size_bytes": 6,
                    "sha256": _sha(b"123456"),
                },
            )
            assert response.status_code == 429
            assert "quota" in response.text
    finally:
        get_settings.cache_clear()


def test_max_size_and_active_upload_limits(s3_endpoint, monkeypatch):
    _clear_active_uploads()
    values = {
        "SLUICE_ARTIFACT_BACKEND": "s3",
        "SLUICE_ARTIFACT_BUCKET": "sluice-artifacts",
        "SLUICE_ARTIFACT_S3_ENDPOINT": s3_endpoint,
        "SLUICE_ARTIFACT_S3_PUBLIC_ENDPOINT": s3_endpoint,
        "SLUICE_ARTIFACT_S3_ACCESS_KEY": S3_USER,
        "SLUICE_ARTIFACT_S3_SECRET_KEY": S3_PASSWORD,
        "SLUICE_ARTIFACT_MAX_SIZE_BYTES": "5",
        "SLUICE_ARTIFACT_MAX_ACTIVE_UPLOADS": "1",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            too_large = client.post(
                "/v1/artifacts/uploads",
                json={
                    "name": "too-large.gguf",
                    "artifact_format": "gguf",
                    "size_bytes": 6,
                    "sha256": _sha(b"123456"),
                },
            )
            assert too_large.status_code == 413

            upload = _start_upload(client, size_bytes=1, sha256=_sha(b"a"))
            second = client.post(
                "/v1/artifacts/uploads",
                json={
                    "name": "second.gguf",
                    "artifact_format": "gguf",
                    "size_bytes": 1,
                    "sha256": _sha(b"b"),
                },
            )
            assert second.status_code == 429
            assert (
                client.delete(
                    f"/v1/artifacts/uploads/{upload['upload_id']}"
                ).status_code
                == 204
            )
    finally:
        get_settings.cache_clear()


def test_worker_download_is_internal_authenticated_and_uses_private_endpoint(
    artifact_client, s3_endpoint
):
    from app.services.artifact_store import S3ArtifactStore

    client = artifact_client
    data = b"worker-model"
    upload = _start_upload(
        client,
        name="worker.gguf",
        size_bytes=len(data),
        sha256=_sha(data),
    )
    _put(upload["files"][0]["url"], data)
    artifact = _complete(client, upload["upload_id"]).json()
    assert artifact["status"] == "ready"

    denied = client.get(f"/v1/artifacts/{artifact['id']}/worker-download")
    assert denied.status_code == 401
    allowed = client.get(
        f"/v1/artifacts/{artifact['id']}/worker-download",
        headers={"X-Internal-Token": "test-internal-token"},
    )
    assert allowed.status_code == 200, allowed.text
    item = allowed.json()["files"][0]
    assert item["path"] == "worker.gguf"
    assert item["size_bytes"] == len(data)
    assert item["sha256"] == f"sha256:{_sha(data)}"
    assert httpx.get(item["url"], timeout=30).content == data

    store = S3ArtifactStore(
        bucket="sluice-artifacts",
        endpoint_url=s3_endpoint,
        public_endpoint_url="http://public.invalid:9000",
        region="us-east-1",
        access_key=S3_USER,
        secret_key=S3_PASSWORD,
    )
    key = artifact["manifest"][0]["object_key"]
    public_url = run(store.presign_get(key, 60))
    worker_url = run(store.presign_worker_get(key, 60))
    assert "public.invalid" in public_url
    assert worker_url.startswith(s3_endpoint)
