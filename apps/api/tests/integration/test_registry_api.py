"""Registry CRUD over real PostgreSQL, exercised through the HTTP API."""

import uuid

from app.main import app  # noqa: F401  (ensures routes registered)


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def test_model_version_lifecycle(client):
    slug = _slug("fraud")
    try:
        created = client.post(
            "/v1/models",
            json={
                "name": "Fraud Detector",
                "slug": slug,
                "description": "Scores card transactions",
                "model_type": "traditional_ml",
            },
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["slug"] == slug
        assert body["name"] == "Fraud Detector"
        assert body["model_type"] == "traditional_ml"
        assert body["id"] is not None

        duplicate = client.post(
            "/v1/models",
            json={"name": "Another", "slug": slug, "model_type": "llm"},
        )
        assert duplicate.status_code == 409

        listed = client.get("/v1/models")
        assert listed.status_code == 200
        assert any(item["slug"] == slug for item in listed.json())

        read = client.get(f"/v1/models/{slug}")
        assert read.status_code == 200
        assert read.json() == body

        updated = client.patch(
            f"/v1/models/{slug}", json={"description": "Updated description"}
        )
        assert updated.status_code == 200
        assert updated.json()["description"] == "Updated description"
        assert updated.json()["name"] == "Fraud Detector"

        version = client.post(
            f"/v1/models/{slug}/versions",
            json={
                "version": "1.0.0",
                "runtime": "sklearn",
                "artifact_uri": "s3://sluice-models/fraud/1.0.0/",
                "runtime_config": {"n_estimators": 100},
            },
        )
        assert version.status_code == 201, version.text
        version_body = version.json()
        assert version_body["model_id"] == body["id"]
        assert version_body["runtime_config"] == {"n_estimators": 100}

        duplicate_version = client.post(
            f"/v1/models/{slug}/versions",
            json={
                "version": "1.0.0",
                "runtime": "sklearn",
                "artifact_uri": "s3://sluice-models/fraud/1.0.0/",
            },
        )
        assert duplicate_version.status_code == 409

        versions = client.get(f"/v1/models/{slug}/versions")
        assert versions.status_code == 200
        assert [item["version"] for item in versions.json()] == ["1.0.0"]

        single = client.get(f"/v1/models/{slug}/versions/1.0.0")
        assert single.status_code == 200
        assert single.json() == version_body

        deleted_version = client.delete(f"/v1/models/{slug}/versions/1.0.0")
        assert deleted_version.status_code == 204
        assert client.get(f"/v1/models/{slug}/versions/1.0.0").status_code == 404

        # A second version proves model deletion removes its versions too.
        assert (
            client.post(
                f"/v1/models/{slug}/versions",
                json={
                    "version": "2.0.0",
                    "runtime": "sklearn",
                    "artifact_uri": "s3://sluice-models/fraud/2.0.0/",
                },
            ).status_code
            == 201
        )
        assert client.delete(f"/v1/models/{slug}").status_code == 204
        assert client.get(f"/v1/models/{slug}").status_code == 404
        assert client.get(f"/v1/models/{slug}/versions").status_code == 404
    finally:
        client.delete(f"/v1/models/{slug}")


def test_slug_is_derived_from_name(client):
    suffix = uuid.uuid4().hex[:8]
    slug = f"derived-model-{suffix}"
    try:
        created = client.post(
            "/v1/models",
            json={"name": f"Derived Model {suffix}", "model_type": "llm"},
        )
        assert created.status_code == 201, created.text
        assert created.json()["slug"] == slug
    finally:
        client.delete(f"/v1/models/{slug}")


def test_registry_validation(client):
    bad_type = client.post(
        "/v1/models", json={"name": "Bad", "model_type": "transformer"}
    )
    assert bad_type.status_code == 422

    blank_name = client.post("/v1/models", json={"name": "   ", "model_type": "llm"})
    assert blank_name.status_code == 422

    bad_slug = client.post(
        "/v1/models",
        json={"name": "Bad Slug", "slug": "Not A Slug", "model_type": "llm"},
    )
    assert bad_slug.status_code == 422

    missing_model = client.post(
        "/v1/models/no-such-model/versions",
        json={
            "version": "1.0.0",
            "runtime": "sklearn",
            "artifact_uri": "s3://x/",
        },
    )
    assert missing_model.status_code == 404


def test_embedding_model_type_is_accepted(client):
    slug = f"embed-{uuid.uuid4().hex[:8]}"
    created = client.post(
        "/v1/models",
        json={
            "name": "Embedding Model",
            "slug": slug,
            "model_type": "embedding",
            "metadata": {"family": "nomic-bert"},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["model_type"] == "embedding"
    assert created.json()["task"] == "embeddings"
    assert created.json()["metadata"] == {"family": "nomic-bert"}


def test_artifact_metadata_and_checksum_are_persisted(client):
    slug = f"artifact-{uuid.uuid4().hex[:8]}"
    assert (
        client.post(
            "/v1/models",
            json={"name": slug, "slug": slug, "model_type": "llm"},
        ).status_code
        == 201
    )
    checksum = "a" * 64
    created = client.post(
        f"/v1/models/{slug}/versions",
        json={
            "version": "1.0.0",
            "runtime": "vllm",
            "artifact_uri": "s3://bucket/model.gguf",
            "artifact_checksum": checksum,
            "artifact_size_bytes": 1234,
            "metadata": {"quantization": "q4_k_m"},
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["artifact_format"] == "gguf"
    assert body["artifact_checksum"] == f"sha256:{checksum}"
    assert body["artifact_size_bytes"] == 1234
    assert body["metadata"] == {"quantization": "q4_k_m"}


def test_version_validation(client):
    slug = _slug("validate")
    try:
        assert (
            client.post(
                "/v1/models",
                json={"name": "Validated", "slug": slug, "model_type": "llm"},
            ).status_code
            == 201
        )

        assert (
            client.post(
                f"/v1/models/{slug}/versions",
                json={
                    "version": "1.0.0",
                    "runtime": "tensorrt",
                    "artifact_uri": "s3://x/",
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/v1/models/{slug}/versions",
                json={"version": "1.0.0", "runtime": "sklearn", "artifact_uri": ""},
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/v1/models/{slug}/versions",
                json={
                    "version": "bad/version",
                    "runtime": "sklearn",
                    "artifact_uri": "s3://x/",
                },
            ).status_code
            == 422
        )
        # artifact_uri is required: omitting it is a schema error.
        assert (
            client.post(
                f"/v1/models/{slug}/versions",
                json={"version": "1.0.0", "runtime": "sklearn"},
            ).status_code
            == 422
        )
        assert client.get(f"/v1/models/{slug}/versions/9.9.9").status_code == 404
        assert client.delete(f"/v1/models/{slug}/versions/9.9.9").status_code == 404
    finally:
        client.delete(f"/v1/models/{slug}")
