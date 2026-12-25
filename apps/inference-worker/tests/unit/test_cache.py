import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from sluice_worker.cache import (
    ArtifactCache,
    CacheCapacityError,
    ChecksumError,
    ManifestError,
    validate_manifest,
)

pytestmark = pytest.mark.anyio


def file_manifest(path: Path, name: str) -> tuple[dict, dict]:
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    item = {"path": name, "size_bytes": len(data), "sha256": sha}
    url = {
        "path": name,
        "url": f"file://{path}",
        "size_bytes": len(data),
        "sha256": f"sha256:{sha}",
    }
    return item, url


async def test_cache_materializes_and_verifies(tmp_path):
    source = tmp_path / "model.gguf"
    source.write_bytes(b"gguf-bytes")
    manifest = [file_manifest(source, "model.gguf")[0]]
    files = [file_manifest(source, "model.gguf")[1]]
    cache = ArtifactCache(tmp_path / "cache")
    path = await cache.acquire(
        artifact_id=1, manifest=manifest, files=files, lease_id="d1"
    )
    assert (path / "model.gguf").read_bytes() == b"gguf-bytes"
    assert (path / ".ready").is_file()
    assert cache.leases(cache.key_for(1, manifest)) == {"d1"}


async def test_checksum_mismatch_leaves_no_ready_directory(tmp_path):
    source = tmp_path / "model.gguf"
    source.write_bytes(b"gguf-bytes")
    manifest = [file_manifest(source, "model.gguf")[0]]
    manifest[0]["sha256"] = "0" * 64
    files = [file_manifest(source, "model.gguf")[1]]
    cache = ArtifactCache(tmp_path / "cache")
    with pytest.raises(ChecksumError):
        await cache.acquire(
            artifact_id=1, manifest=manifest, files=files, lease_id="d1"
        )
    assert [
        p for p in (tmp_path / "cache").iterdir() if not p.name.startswith(".")
    ] == []
    assert cache.leases(cache.key_for(1, manifest)) == set()


def test_manifest_rejects_path_traversal():
    for bad in ["../model.gguf", "/etc/passwd", "a/../../b", "a\\b"]:
        with pytest.raises(ManifestError):
            validate_manifest([{"path": bad, "size_bytes": 1, "sha256": "a" * 64}])


async def test_concurrent_acquire_downloads_once(tmp_path):
    source = tmp_path / "model.gguf"
    source.write_bytes(b"x" * 128)
    manifest = [file_manifest(source, "model.gguf")[0]]
    files = [file_manifest(source, "model.gguf")[1]]
    calls = 0

    async def downloader(url, dest):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        dest.write_bytes(source.read_bytes())

    cache = ArtifactCache(tmp_path / "cache", downloader=downloader)
    first, second = await asyncio.gather(
        cache.acquire(artifact_id=1, manifest=manifest, files=files, lease_id="d1"),
        cache.acquire(artifact_id=1, manifest=manifest, files=files, lease_id="d2"),
    )
    assert first == second
    assert calls == 1
    assert cache.leases(cache.key_for(1, manifest)) == {"d1", "d2"}


async def test_lease_protects_from_eviction(tmp_path):
    first = tmp_path / "first.gguf"
    second = tmp_path / "second.gguf"
    first.write_bytes(b"a" * 100)
    second.write_bytes(b"b" * 100)
    m1, f1 = file_manifest(first, "first.gguf")
    m2, f2 = file_manifest(second, "second.gguf")
    cache = ArtifactCache(tmp_path / "cache", max_bytes=150)
    p1 = await cache.acquire(artifact_id=1, manifest=[m1], files=[f1], lease_id="d1")
    with pytest.raises(CacheCapacityError):
        await cache.acquire(artifact_id=2, manifest=[m2], files=[f2], lease_id="d2")
    assert p1.is_dir()
    cache.release("d1")
    p2 = await cache.acquire(artifact_id=2, manifest=[m2], files=[f2], lease_id="d2")
    assert p2.is_dir()
    assert not p1.exists()


async def test_startup_recovery_removes_interrupted_downloads(tmp_path):
    root = tmp_path / "cache"
    (root / ".tmp-abandoned").mkdir(parents=True)
    (root / ".tmp-abandoned" / "partial").write_text("partial")
    (root / "incomplete").mkdir()
    (root / "complete").mkdir()
    (root / "complete" / ".ready").write_text(
        json.dumps({"total_bytes": 1, "digest": "x"})
    )
    cache = ArtifactCache(root)
    assert cache.startup_recovery() == 2
    assert not (root / ".tmp-abandoned").exists()
    assert not (root / "incomplete").exists()
    assert (root / "complete").exists()
