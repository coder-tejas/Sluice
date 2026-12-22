import asyncio
import hashlib

import pytest

from app.services.artifact_store import (
    ArtifactStoreError,
    ArtifactVerificationError,
    LocalArtifactStore,
    object_key_for,
    safe_object_path,
)


def run(coro):
    return asyncio.run(coro)


def test_local_store_verifies_bytes_and_deletes(tmp_path):
    store = LocalArtifactStore(str(tmp_path))
    payload = b"model-bytes"
    key = object_key_for("artifacts/test/", "model.gguf")
    path = tmp_path / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)

    digest = hashlib.sha256(payload).hexdigest()
    run(store.verify(key, len(payload), digest))
    assert run(store.exists(key)) is True
    assert run(store.presign_get(key, 60)).startswith("file://")
    run(store.delete(key))
    assert run(store.exists(key)) is False


def test_local_store_rejects_checksum_and_size_mismatch(tmp_path):
    store = LocalArtifactStore(str(tmp_path))
    key = object_key_for("artifacts/test/", "model.gguf")
    path = tmp_path / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"bytes")

    with pytest.raises(ArtifactVerificationError):
        run(store.verify(key, 6, hashlib.sha256(b"bytes").hexdigest()))
    with pytest.raises(ArtifactVerificationError):
        run(store.verify(key, 5, "0" * 64))


def test_manifest_paths_cannot_escape_prefix():
    assert safe_object_path("weights/model-0001.safetensors") == (
        "weights/model-0001.safetensors"
    )
    for path in ("../secret", "/absolute", "a//b", "a/./b", "a\\b"):
        with pytest.raises(ValueError):
            safe_object_path(path)
    with pytest.raises(ArtifactStoreError):
        LocalArtifactStore("/tmp")._path("../escape")
