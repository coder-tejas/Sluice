import asyncio
import hashlib

import pytest

from app.services.artifact_cache import ArtifactCache, ArtifactCacheError


def run(coro):
    return asyncio.run(coro)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_cache_downloads_once_and_reuses_verified_bytes(tmp_path):
    cache = ArtifactCache(str(tmp_path), 1024 * 1024)
    data = b"weights"
    calls = 0

    async def downloader(path):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        path.write_bytes(data)

    async def scenario():
        first = await cache.acquire(_digest(data), len(data), downloader)
        second = await cache.acquire(_digest(data), len(data), downloader)
        return first, second

    first, second = run(scenario())
    assert first == second
    assert first.read_bytes() == data
    assert calls == 1


def test_cache_deduplicates_concurrent_downloads(tmp_path):
    cache = ArtifactCache(str(tmp_path), 1024 * 1024)
    data = b"concurrent-weights"
    calls = 0

    async def downloader(path):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        path.write_bytes(data)

    async def scenario():
        return await asyncio.gather(
            *[cache.acquire(_digest(data), len(data), downloader) for _ in range(4)]
        )

    paths = run(scenario())
    assert len(set(paths)) == 1
    assert calls == 1


def test_cache_rejects_checksum_mismatch_without_committing(tmp_path):
    cache = ArtifactCache(str(tmp_path), 1024 * 1024)
    data = b"expected"
    bad = b"different"

    async def downloader(path):
        path.write_bytes(bad)

    with pytest.raises(ArtifactCacheError):
        run(cache.acquire(_digest(data), len(data), downloader))
    assert run(cache.size()) == 0
    assert not [p for p in tmp_path.rglob("*.part")]


def test_cache_evicts_least_recently_used_and_bounds_disk(tmp_path):
    cache = ArtifactCache(str(tmp_path), 20)

    async def store(data):
        async def downloader(path):
            path.write_bytes(data)

        return await cache.acquire(_digest(data), len(data), downloader)

    async def scenario():
        await store(b"a" * 8)
        await store(b"b" * 8)
        await store(b"c" * 8)

    run(scenario())
    assert run(cache.size()) <= 20
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 2


def test_cache_rejects_digest_injection(tmp_path):
    cache = ArtifactCache(str(tmp_path), 100)
    with pytest.raises(ValueError):
        run(cache.acquire("../escape", 1, lambda path: None))
