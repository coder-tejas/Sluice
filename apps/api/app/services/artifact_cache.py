"""Worker-side artifact cache foundation.

Checksum-keyed, atomic, bounded, and deduplicated across concurrent downloads.
The cache stores verified bytes only; callers provide the actual downloader.
"""

import asyncio
import hashlib
import os
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

CHUNK_SIZE = 1024 * 1024


class ArtifactCacheError(Exception):
    pass


class ArtifactCache:
    def __init__(self, root: str, max_bytes: int):
        if max_bytes <= 0:
            raise ValueError("cache max_bytes must be positive")
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    def _digest(self, sha256: str) -> str:
        digest = sha256.lower().removeprefix("sha256:")
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("cache key must be a SHA-256 hex digest")
        return digest

    def _path(self, digest: str) -> Path:
        return self.root / digest[:2] / digest

    async def acquire(
        self,
        sha256: str,
        expected_size: int,
        downloader: Callable[[Path], Awaitable[None]],
    ) -> Path:
        digest = self._digest(sha256)
        lock, users = self._locks.get(digest, (asyncio.Lock(), 0))
        self._locks[digest] = (lock, users + 1)
        try:
            async with lock:
                path = self._path(digest)
                if await self._valid(path, expected_size, digest):
                    await asyncio.to_thread(os.utime, path, None)
                    return path

                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_name(f".{digest}.{uuid.uuid4().hex}.part")
                try:
                    await downloader(temp)
                    await self._verify(temp, expected_size, digest)
                    await self._make_room(expected_size, protect=temp)
                    await asyncio.to_thread(os.replace, temp, path)
                    return path
                except Exception:
                    temp.unlink(missing_ok=True)
                    raise
        finally:
            lock, users = self._locks[digest]
            if users == 1:
                del self._locks[digest]
            else:
                self._locks[digest] = (lock, users - 1)

    async def _valid(self, path: Path, expected_size: int, digest: str) -> bool:
        if not path.is_file():
            return False
        try:
            await self._verify(path, expected_size, digest)
            return True
        except ArtifactCacheError:
            path.unlink(missing_ok=True)
            return False

    async def _verify(self, path: Path, expected_size: int, digest: str) -> None:
        def _hash():
            actual = hashlib.sha256()
            size = 0
            with path.open("rb") as handle:
                while chunk := handle.read(CHUNK_SIZE):
                    actual.update(chunk)
                    size += len(chunk)
            return size, actual.hexdigest()

        size, actual = await asyncio.to_thread(_hash)
        if size != expected_size:
            raise ArtifactCacheError(
                f"cached artifact size mismatch: expected {expected_size}, got {size}"
            )
        if actual != digest:
            raise ArtifactCacheError("cached artifact SHA-256 mismatch")

    async def _make_room(self, incoming: int, *, protect: Path) -> None:
        if incoming > self.max_bytes:
            raise ArtifactCacheError("artifact exceeds cache capacity")

        def _trim():
            files = [
                candidate
                for candidate in self.root.rglob("*")
                if candidate.is_file() and candidate != protect
            ]
            total = sum(candidate.stat().st_size for candidate in files)
            for candidate in sorted(files, key=lambda item: item.stat().st_mtime):
                if total + incoming <= self.max_bytes:
                    break
                total -= candidate.stat().st_size
                candidate.unlink(missing_ok=True)
                parent = candidate.parent
                if parent != self.root and not any(parent.iterdir()):
                    parent.rmdir()

        await asyncio.to_thread(_trim)

    async def size(self) -> int:
        return await asyncio.to_thread(
            lambda: sum(
                path.stat().st_size for path in self.root.rglob("*") if path.is_file()
            )
        )

    async def clear(self) -> None:
        await asyncio.to_thread(self._clear)

    def _clear(self) -> None:
        for path in self.root.rglob("*"):
            if path.is_file():
                path.unlink(missing_ok=True)
        for path in sorted(self.root.rglob("*"), reverse=True):
            if path.is_dir() and path != self.root:
                try:
                    path.rmdir()
                except OSError:
                    pass
