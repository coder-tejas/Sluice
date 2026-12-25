"""Router-side routing table built from the control-plane snapshot.

The router never touches PostgreSQL. A background task refreshes an immutable
snapshot from an authenticated internal endpoint; requests read the current
snapshot without awaiting the control plane. Last-known-good is preserved on
failure, but it is only used until `max_age`; after that, requests fail closed
instead of routing on indefinitely stale state.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

import httpx
import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = structlog.get_logger("sluice_router.routing")

SUPPORTED_RUNTIMES = frozenset({"llama_cpp_external", "llama_cpp_managed", "vllm"})
CAPABILITIES = frozenset({"chat", "embeddings"})
RETRYABLE_STATUS = frozenset({502, 503, 504})


class RoutingError(Exception):
    reason = "routing_error"


class UnknownModelError(RoutingError):
    reason = "unknown_model"


class ModelUnavailableError(RoutingError):
    reason = "model_unavailable"


class StaleRoutingError(RoutingError):
    reason = "stale_snapshot"


class NoWorkerError(RoutingError):
    reason = "no_worker"


class RoutingFetchError(Exception):
    pass


class RoutingAuthError(RoutingFetchError):
    pass


class RoutingMalformedError(Exception):
    pass


class SnapshotVersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    version_id: int
    ready: bool


class SnapshotModelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    model_id: int
    versions: list[SnapshotVersionIn]


class SnapshotDeploymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deployment_id: int
    model_id: int
    version_id: int
    model: str
    model_version: str
    runtime: str
    worker_endpoint: str
    capabilities: list[str] = Field(default_factory=lambda: ["chat"])
    upstream_model: str | None = None


class SnapshotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: str
    generated_at: datetime
    models: list[SnapshotModelIn]
    deployments: list[SnapshotDeploymentIn]


@dataclass(frozen=True)
class RouteEntry:
    deployment_id: int
    model_id: int
    version_id: int
    model: str
    model_version: str
    runtime: str
    worker_endpoint: str
    capabilities: tuple[str, ...]
    upstream_model: str | None

    @property
    def upstream_name(self) -> str:
        return self.upstream_model or self.model


@dataclass(frozen=True)
class ModelRoutes:
    model_id: int
    versions: dict[str, tuple[int, bool]]


@dataclass(frozen=True)
class RouteSnapshot:
    revision: str
    generated_at: datetime
    fetched_at: float
    models: dict[str, ModelRoutes]
    entries_by_version: dict[tuple[int, int], tuple[RouteEntry, ...]]

    @property
    def eligible_deployments(self) -> int:
        return sum(len(entries) for entries in self.entries_by_version.values())


class RouteLease:
    def __init__(self, table: "RoutingTable", entry: RouteEntry):
        self.table = table
        self.entry = entry
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        self.table._release(self.entry.deployment_id)


def _valid_endpoint(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return False
    return (
        parts.scheme in {"http", "https"}
        and bool(parts.netloc)
        and not parts.username
        and not parts.password
        and not parts.query
        and not parts.fragment
    )


def _build_snapshot(payload: dict, fetched_at: float) -> RouteSnapshot:
    try:
        incoming = SnapshotIn.model_validate(payload)
    except ValidationError as exc:
        raise RoutingMalformedError(str(exc))

    models: dict[str, ModelRoutes] = {}
    for model in incoming.models:
        models[model.id] = ModelRoutes(
            model_id=model.model_id,
            versions={
                version.version: (version.version_id, version.ready)
                for version in model.versions
            },
        )

    entries: dict[tuple[int, int], list[RouteEntry]] = {}
    for deployment in incoming.deployments:
        if deployment.runtime not in SUPPORTED_RUNTIMES:
            continue
        if not _valid_endpoint(deployment.worker_endpoint):
            continue
        if not deployment.capabilities:
            continue
        capabilities = tuple(
            name for name in ("chat", "embeddings") if name in deployment.capabilities
        )
        if not capabilities:
            continue
        info = models.get(deployment.model)
        if info is None or info.model_id != deployment.model_id:
            continue
        version = info.versions.get(deployment.model_version)
        if version is None or version[0] != deployment.version_id:
            continue
        entry = RouteEntry(
            deployment_id=deployment.deployment_id,
            model_id=deployment.model_id,
            version_id=deployment.version_id,
            model=deployment.model,
            model_version=deployment.model_version,
            runtime=deployment.runtime,
            worker_endpoint=deployment.worker_endpoint.rstrip("/"),
            capabilities=capabilities,
            upstream_model=deployment.upstream_model,
        )
        entries.setdefault((deployment.model_id, deployment.version_id), []).append(
            entry
        )

    frozen_entries = {
        key: tuple(sorted(value, key=lambda item: item.deployment_id))
        for key, value in entries.items()
    }
    # A ready flag without a usable deployment is not routable.
    models = {
        model_id: ModelRoutes(
            model_id=info.model_id,
            versions={
                version: (
                    version_id,
                    ready and (info.model_id, version_id) in frozen_entries,
                )
                for version, (version_id, ready) in info.versions.items()
            },
        )
        for model_id, info in models.items()
    }
    return RouteSnapshot(
        revision=incoming.revision,
        generated_at=incoming.generated_at,
        fetched_at=fetched_at,
        models=models,
        entries_by_version=frozen_entries,
    )


class RoutingTable:
    """Immutable snapshot state plus selection, cooldown, and in-flight counts."""

    def __init__(
        self,
        loader: Callable[[], Awaitable[dict]],
        *,
        refresh_interval: float = 10.0,
        max_age: float = 60.0,
        cooldown: float = 5.0,
        metrics=None,
    ):
        self._loader = loader
        self.refresh_interval = refresh_interval
        self.max_age = max_age
        self.cooldown = cooldown
        self.metrics = metrics
        self._snapshot: RouteSnapshot | None = None
        self._task: asyncio.Task | None = None
        self._round_robin: dict[int, int] = {}
        self._in_flight: dict[int, int] = {}
        self._cooldown_until: dict[int, float] = {}

    @property
    def snapshot(self) -> RouteSnapshot | None:
        return self._snapshot

    def age(self) -> float | None:
        if self._snapshot is None:
            return None
        return max(0.0, time.monotonic() - self._snapshot.fetched_at)

    def is_stale(self) -> bool:
        age = self.age()
        return age is None or age > self.max_age

    async def load_once(self) -> bool:
        started = time.monotonic()
        outcome = "success"
        try:
            payload = await self._loader()
            snapshot = _build_snapshot(payload, time.monotonic())
        except RoutingAuthError:
            outcome = "auth_error"
            logger.warning("routing_snapshot_auth_failed")
        except RoutingMalformedError as exc:
            outcome = "malformed"
            logger.warning("routing_snapshot_malformed", error=str(exc)[:300])
        except RoutingFetchError as exc:
            outcome = "fetch_error"
            logger.warning("routing_snapshot_fetch_failed", error=str(exc)[:300])
        except Exception:
            outcome = "error"
            logger.exception("routing_snapshot_refresh_failed")
        else:
            self._snapshot = snapshot
            self._prune()
            logger.info(
                "routing_snapshot_loaded",
                revision=snapshot.revision,
                models=len(snapshot.models),
                deployments=snapshot.eligible_deployments,
            )
            if self.metrics is not None:
                self.metrics.routing_snapshot_refresh.labels(outcome="success").inc()
                self.metrics.routing_snapshot_refresh_duration.observe(
                    time.monotonic() - started
                )
            return True

        if self.metrics is not None:
            self.metrics.routing_snapshot_refresh.labels(outcome=outcome).inc()
            self.metrics.routing_snapshot_refresh_duration.observe(
                time.monotonic() - started
            )
        return False

    async def start(self) -> None:
        await self.load_once()
        if self._task is None:
            self._task = asyncio.create_task(
                self._refresh_loop(), name="routing-refresh"
            )

    async def _refresh_loop(self) -> None:
        while True:
            await asyncio.sleep(self.refresh_interval)
            await self.load_once()

    async def aclose(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def _prune(self) -> None:
        snapshot = self._snapshot
        if snapshot is None:
            return
        versions = {version_id for _, version_id in snapshot.entries_by_version}
        for version_id in list(self._round_robin):
            if version_id not in versions:
                self._round_robin.pop(version_id, None)
        deployments = {
            entry.deployment_id
            for entries in snapshot.entries_by_version.values()
            for entry in entries
        }
        for deployment_id in list(self._cooldown_until):
            if deployment_id not in deployments:
                self._cooldown_until.pop(deployment_id, None)
        for deployment_id in list(self._in_flight):
            if deployment_id not in deployments and self._in_flight[deployment_id] <= 0:
                self._in_flight.pop(deployment_id, None)

    def _cooling(self, deployment_id: int) -> bool:
        until = self._cooldown_until.get(deployment_id)
        if until is None:
            return False
        if until <= time.monotonic():
            self._cooldown_until.pop(deployment_id, None)
            return False
        return True

    def acquire(
        self,
        requested: str,
        exclude: frozenset[int] = frozenset(),
        *,
        operation: str = "chat",
    ) -> RouteLease:
        snapshot = self._snapshot
        if snapshot is None or self.is_stale():
            raise StaleRoutingError("routing snapshot is unavailable or stale")

        model_name, separator, version_name = requested.partition("@")
        info = snapshot.models.get(model_name)
        if info is None:
            raise UnknownModelError(requested)

        if separator:
            target = info.versions.get(version_name)
            if target is None:
                raise UnknownModelError(requested)
            version_id, ready = target
            if not ready:
                raise ModelUnavailableError(requested)
        else:
            ready_versions = [
                version_id
                for version_id, is_ready in info.versions.values()
                if is_ready
            ]
            if not ready_versions:
                raise ModelUnavailableError(requested)
            version_id = max(ready_versions)

        entries = snapshot.entries_by_version.get((info.model_id, version_id), ())
        if not entries:
            raise ModelUnavailableError(requested)

        compatible = [entry for entry in entries if operation in entry.capabilities]
        if not compatible:
            raise ModelUnavailableError(
                f"no worker supports {operation} for {requested}"
            )
        candidates = [
            entry
            for entry in compatible
            if entry.deployment_id not in exclude
            and not self._cooling(entry.deployment_id)
        ]
        if not candidates:
            raise NoWorkerError(f"no eligible worker for {requested}")

        index = self._round_robin.get(version_id, 0) % len(candidates)
        self._round_robin[version_id] = index + 1
        entry = candidates[index]
        self._in_flight[entry.deployment_id] = (
            self._in_flight.get(entry.deployment_id, 0) + 1
        )
        return RouteLease(self, entry)

    def _release(self, deployment_id: int) -> None:
        count = self._in_flight.get(deployment_id, 0) - 1
        if count <= 0:
            self._in_flight.pop(deployment_id, None)
        else:
            self._in_flight[deployment_id] = count

    def mark_failure(self, deployment_id: int) -> None:
        self._cooldown_until[deployment_id] = time.monotonic() + self.cooldown

    def mark_success(self, deployment_id: int) -> None:
        self._cooldown_until.pop(deployment_id, None)

    def in_flight(self, deployment_id: int) -> int:
        return self._in_flight.get(deployment_id, 0)

    def cooling_workers(self) -> int:
        return sum(1 for key in list(self._cooldown_until) if self._cooling(key))

    def route_ids(self) -> list[str]:
        snapshot = self._snapshot
        if snapshot is None or self.is_stale():
            raise StaleRoutingError("routing snapshot is unavailable or stale")
        ids: list[str] = []
        for model_name, info in sorted(snapshot.models.items()):
            ready = sorted(
                version for version, (_, is_ready) in info.versions.items() if is_ready
            )
            if not ready:
                continue
            ids.append(model_name)
            ids.extend(f"{model_name}@{version}" for version in ready)
        return ids


class HttpRoutingTable(RoutingTable):
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        refresh_interval: float = 10.0,
        timeout: float = 3.0,
        max_age: float = 60.0,
        cooldown: float = 5.0,
        metrics=None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.token = token
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout, connect=min(timeout, 2.0)),
            transport=transport,
        )
        super().__init__(
            self._fetch,
            refresh_interval=refresh_interval,
            max_age=max_age,
            cooldown=cooldown,
            metrics=metrics,
        )

    async def _fetch(self) -> dict:
        try:
            response = await self.client.get(
                "/v1/routing/snapshot",
                headers={"X-Internal-Token": self.token},
            )
        except httpx.TimeoutException as exc:
            raise RoutingFetchError(f"timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise RoutingFetchError(type(exc).__name__) from exc
        if response.status_code in (401, 403):
            raise RoutingAuthError("control plane rejected the internal token")
        if response.status_code != 200:
            raise RoutingFetchError(f"HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise RoutingMalformedError("snapshot is not JSON") from exc
        if not isinstance(payload, dict):
            raise RoutingMalformedError("snapshot must be a JSON object")
        return payload

    async def aclose(self) -> None:
        await super().aclose()
        await self.client.aclose()
