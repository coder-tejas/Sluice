"""API key verification.

The router stays database-free: it asks the control plane whether a key is
valid and caches the answer for a short TTL.
"""

import hashlib
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class KeyInfo:
    key_id: int
    key_prefix: str


class AuthUnavailableError(Exception):
    """The control plane could not be reached."""


class KeyVerifier:
    async def verify(self, key: str) -> KeyInfo | None:
        raise NotImplementedError

    async def aclose(self) -> None:
        return None


class StaticVerifier(KeyVerifier):
    """Test double: fixed mapping of key -> KeyInfo."""

    def __init__(self, keys: dict[str, KeyInfo]):
        self.keys = keys

    async def verify(self, key: str) -> KeyInfo | None:
        return self.keys.get(key)


class ControlPlaneVerifier(KeyVerifier):
    MAX_CACHE_ENTRIES = 1024

    def __init__(
        self,
        base_url: str,
        ttl: float = 30.0,
        timeout: float = 2.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.ttl = ttl
        self.client = httpx.AsyncClient(
            base_url=self.base_url, timeout=timeout, transport=transport
        )
        # Keyed by hash so raw secrets are not held in memory.
        self.cache: dict[str, tuple[float, KeyInfo | None]] = {}

    async def verify(self, key: str) -> KeyInfo | None:
        cache_key = hashlib.sha256(key.encode()).hexdigest()
        now = time.monotonic()
        cached = self.cache.get(cache_key)
        if cached is not None and cached[0] > now:
            return cached[1]

        try:
            response = await self.client.post("/v1/auth/verify", json={"key": key})
        except httpx.HTTPError as exc:
            raise AuthUnavailableError(str(exc)) from exc
        if response.status_code >= 500:
            raise AuthUnavailableError(f"control plane returned {response.status_code}")

        body = response.json()
        info = (
            KeyInfo(key_id=body["key_id"], key_prefix=body["key_prefix"])
            if body.get("valid")
            else None
        )
        if len(self.cache) >= self.MAX_CACHE_ENTRIES:
            self.cache.clear()
        self.cache[cache_key] = (now + self.ttl, info)
        return info

    async def aclose(self) -> None:
        await self.client.aclose()
