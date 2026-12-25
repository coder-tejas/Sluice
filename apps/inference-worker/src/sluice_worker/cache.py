"""Lease-aware artifact cache and materialization for one managed worker."""

import asyncio
import hashlib
import json
import shutil
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path, PurePosixPath
from typing import Any

import httpx

READY_MARKER = ".ready"


class CacheError(Exception):
    pass


class ManifestError(CacheError):
    pass


class CacheCapacityError(CacheError):
    pass


class ChecksumError(CacheError):
    pass


class DownloadError(CacheError):
    pass


def normalize_sha256(value: str) -> str:
    if not isinstance(value, str):
        raise ManifestError("manifest sha256 must be a string")
    value = value.lower()
    if value.startswith("sha256:"):
        value = value.removeprefix("sha256:")
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ManifestError("manifest sha256 is invalid")
    return value


def safe_relative_path(value: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ManifestError("artifact path is invalid")
    if "\\" in value:
        raise ManifestError(f"artifact path contains a backslash: {value}")
    path = PurePosixPath(value)
    if path.is_absolute():
        raise ManifestError(f"artifact path must be relative: {value}")
    if any(part in {"", ".", ".."} for part in path.parts):
        raise ManifestError(f"artifact path escapes its root: {value}")
    if value != str(path):
        raise ManifestError(f"artifact path is not normalized: {value}")
    return value


def validate_manifest(manifest: Any) -> list[dict[str, Any]]:
    if not isinstance(manifest, list) or not manifest:
        raise ManifestError("artifact manifest must be a non-empty list")
    if len(manifest) > 1024:
        raise ManifestError("artifact manifest exceeds 1024 files")
    files: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in manifest:
        if not isinstance(raw, dict):
            raise ManifestError("artifact manifest entries must be objects")
        path = safe_relative_path(raw.get("path"))
        if path in seen:
            raise ManifestError(f"duplicate artifact path: {path}")
        seen.add(path)
        size = raw.get("size_bytes")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ManifestError(f"artifact size is invalid for {path}")
        sha = normalize_sha256(raw.get("sha256"))
        files.append({"path": path, "size_bytes": size, "sha256": sha})
    return files


def manifest_digest(manifest: list[dict[str, Any]]) -> str:
    canonical = json.dumps(
        sorted((item["path"], item["size_bytes"], item["sha256"]) for item in manifest)
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


Downloader = Callable[[str, Path], Awaitable[None]]


class ArtifactCache:
    """Content-addressed, checksum-verified cache with deployment leases.

    A deployment lease protects an artifact directory from eviction. Downloads
    of the same artifact are deduplicated by a per-key lock: waiters re-check
    the ready marker after acquiring and reuse the materialized copy.
    """

    def __init__(
        self,
        root: Path,
        *,
        max_bytes: int | None = None,
        min_free_bytes: int = 0,
        download_timeout: float = 600.0,
        downloader: Downloader | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.root = Path(root)
        self.max_bytes = max_bytes
        self.min_free_bytes = min_free_bytes
        self.download_timeout = download_timeout
        self._downloader = downloader
        self._transport = transport
        self._locks: dict[str, asyncio.Lock] = {}
        self._leases: dict[str, set[str]] = {}
        self._client: httpx.AsyncClient | None = None
        self._capacity_lock = asyncio.Lock()
        self.root.mkdir(parents=True, exist_ok=True)

    def key_for(self, artifact_id: int, manifest: list[dict[str, Any]]) -> str:
        digest = manifest_digest(manifest)[:16]
        return f"artifact-{artifact_id}-{digest}"

    def path_for(self, key: str) -> Path:
        if not key or "/" in key or "\\" in key or key in {".", ".."}:
            raise CacheError("invalid cache key")
        return self.root / key

    def startup_recovery(self) -> int:
        removed = 0
        for entry in self.root.iterdir():
            if not entry.is_dir():
                continue
            if entry.name.startswith(".tmp-"):
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
                continue
            if entry.name.startswith("."):
                continue
            if not (entry / READY_MARKER).is_file():
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
        return removed

    def leases(self, key: str) -> set[str]:
        return set(self._leases.get(key, set()))

    def lease_keys(self, deployment_id: int) -> set[str]:
        return {key for key, owners in self._leases.items() if deployment_id in owners}

    def _ready_path(self, key: str, manifest: list[dict[str, Any]]) -> Path | None:
        path = self.path_for(key)
        marker = path / READY_MARKER
        if not marker.is_file():
            return None
        try:
            metadata = json.loads(marker.read_text())
        except (OSError, ValueError):
            return None
        if metadata.get("digest") != manifest_digest(manifest):
            return None
        for item in manifest:
            file_path = path / item["path"]
            if file_path.is_symlink() or not file_path.is_file():
                return None
            if file_path.stat().st_size != item["size_bytes"]:
                return None
        return path

    def _used_bytes(self) -> int:
        used = 0
        for entry in self.root.iterdir():
            if not entry.is_dir() or entry.name.startswith(".tmp-"):
                continue
            marker = entry / READY_MARKER
            try:
                metadata = json.loads(marker.read_text())
                used += int(metadata.get("total_bytes", 0))
            except (OSError, ValueError, TypeError):
                continue
        return used

    def _evict_to_fit(self, required: int, *, protect: set[str]) -> None:
        if self.max_bytes is None:
            return
        used = self._used_bytes()
        if used + required <= self.max_bytes:
            return
        candidates = []
        for entry in self.root.iterdir():
            if not entry.is_dir() or entry.name.startswith(".tmp-"):
                continue
            if entry.name in protect or entry.name in self._leases:
                continue
            marker = entry / READY_MARKER
            if not marker.is_file():
                continue
            try:
                metadata = json.loads(marker.read_text())
                size = int(metadata.get("total_bytes", 0))
            except (OSError, ValueError, TypeError):
                size = 0
            candidates.append((entry, size, marker.stat().st_mtime))
        for entry, size, _ in sorted(candidates, key=lambda item: item[2]):
            if used + required <= self.max_bytes:
                break
            shutil.rmtree(entry, ignore_errors=True)
            used -= size
        if used + required > self.max_bytes:
            raise CacheCapacityError(
                f"artifact cache capacity exceeded: need {required} bytes, "
                f"{self.max_bytes} bytes configured"
            )

    async def acquire(
        self,
        *,
        artifact_id: int,
        manifest: list[dict[str, Any]],
        files: list[dict[str, Any]],
        lease_id: str,
    ) -> Path:
        clean_manifest = validate_manifest(manifest)
        key = self.key_for(artifact_id, clean_manifest)
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            existing = self._ready_path(key, clean_manifest)
            if existing is not None:
                self._leases.setdefault(key, set()).add(lease_id)
                await asyncio.to_thread(_touch, existing)
                return existing

            total = sum(item["size_bytes"] for item in clean_manifest)
            self._leases.setdefault(key, set()).add(lease_id)
            try:
                await self._ensure_capacity(total, key)
                path = await self._download(
                    key, artifact_id, clean_manifest, files, lease_id
                )
            except Exception:
                self._leases[key].discard(lease_id)
                if not self._leases[key]:
                    self._leases.pop(key, None)
                raise
            return path

    async def _ensure_capacity(self, required: int, protect: str) -> None:
        async with self._capacity_lock:
            self._evict_to_fit(required, protect={protect})
            free = await asyncio.to_thread(lambda: shutil.disk_usage(self.root).free)
            if free - required < self.min_free_bytes:
                raise CacheCapacityError(
                    f"insufficient free disk space: need {required} bytes with "
                    f"{self.min_free_bytes} bytes headroom"
                )

    async def _download(
        self,
        key: str,
        artifact_id: int,
        manifest: list[dict[str, Any]],
        files: list[dict[str, Any]],
        lease_id: str,
    ) -> Path:
        urls: dict[str, str] = {}
        for item in files:
            if not isinstance(item, dict):
                raise ManifestError("worker download entry must be an object")
            path = safe_relative_path(item.get("path"))
            url = item.get("url")
            if not isinstance(url, str) or not url:
                raise ManifestError(f"missing download URL for {path}")
            urls[path] = url

        tmp = self.root / f".tmp-{key}-{uuid.uuid4().hex}"
        tmp.mkdir(parents=True)
        try:
            for item in manifest:
                url = urls.get(item["path"])
                if url is None:
                    raise ManifestError(
                        f"control plane did not authorize file {item['path']}"
                    )
                dest = tmp / item["path"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                self._ensure_within(tmp, dest)
                await self._fetch(url, dest)
                actual_size = dest.stat().st_size
                if actual_size != item["size_bytes"]:
                    raise ChecksumError(
                        f"size mismatch for {item['path']}: expected "
                        f"{item['size_bytes']}, got {actual_size}"
                    )
                digest = await asyncio.to_thread(_sha256_file, dest)
                if digest != item["sha256"]:
                    raise ChecksumError(f"SHA-256 mismatch for {item['path']}")
            total = sum(item["size_bytes"] for item in manifest)
            (tmp / READY_MARKER).write_text(
                json.dumps(
                    {
                        "digest": manifest_digest(manifest),
                        "total_bytes": total,
                        "artifact_id": artifact_id,
                        "files": manifest,
                    },
                    sort_keys=True,
                )
            )
            final = self.path_for(key)
            if final.exists():
                existing = self._ready_path(key, manifest)
                if existing is not None:
                    shutil.rmtree(tmp, ignore_errors=True)
                    return existing
                shutil.rmtree(final, ignore_errors=True)
            tmp.rename(final)
            return final
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise

    def _ensure_within(self, root: Path, path: Path) -> None:
        root_resolved = root.resolve()
        resolved = path.resolve()
        if root_resolved not in resolved.parents:
            raise ManifestError("artifact path escapes the download root")
        current = path
        while current != root:
            if current.is_symlink():
                raise ManifestError("artifact path contains a symlink")
            current = current.parent

    async def _fetch(self, url: str, dest: Path) -> None:
        if self._downloader is not None:
            await self._downloader(url, dest)
            return
        if url.startswith("file://"):
            source = Path(url.removeprefix("file://"))
            await asyncio.to_thread(_copy_file, source, dest)
            return
        if not url.startswith(("http://", "https://")):
            raise DownloadError("unsupported artifact download URL scheme")
        if self._client is None:
            self._client = httpx.AsyncClient(
                follow_redirects=True,
                timeout=httpx.Timeout(self.download_timeout, connect=10.0),
                transport=self._transport,
            )
        try:
            async with self._client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise DownloadError(
                        f"artifact download returned HTTP {response.status_code}"
                    )
                with dest.open("wb") as handle:
                    async for chunk in response.aiter_bytes(1024 * 1024):
                        handle.write(chunk)
        except httpx.HTTPError as exc:
            raise DownloadError(
                f"artifact download failed: {type(exc).__name__}"
            ) from exc

    def release(self, lease_id: str) -> None:
        for key in list(self._leases):
            owners = self._leases.get(key)
            if owners is None:
                continue
            owners.discard(lease_id)
            if not owners:
                self._leases.pop(key, None)

    async def evict_unleased(self) -> int:
        if self.max_bytes is None:
            return 0
        removed = 0
        used = self._used_bytes()
        candidates = []
        for entry in self.root.iterdir():
            if not entry.is_dir() or entry.name.startswith(".tmp-"):
                continue
            if entry.name in self._leases:
                continue
            marker = entry / READY_MARKER
            if not marker.is_file():
                continue
            try:
                metadata = json.loads(marker.read_text())
                size = int(metadata.get("total_bytes", 0))
            except (OSError, ValueError, TypeError):
                size = 0
            candidates.append((entry, size, marker.stat().st_mtime))
        for entry, size, _ in sorted(candidates, key=lambda item: item[2]):
            if used <= self.max_bytes:
                break
            shutil.rmtree(entry, ignore_errors=True)
            used -= size
            removed += 1
        return removed

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def _touch(path: Path) -> None:
    marker = path / READY_MARKER
    try:
        marker.touch()
    except OSError:
        pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_file(source: Path, dest: Path) -> None:
    if not source.is_file():
        raise DownloadError("artifact source is missing")
    with source.open("rb") as src, dest.open("wb") as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
