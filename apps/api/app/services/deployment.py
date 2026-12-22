"""Deployment lifecycle.

Desired state records operator intent; observed state records what Sluice has
actually verified. A deployment becomes READY only after the runtime adapter
reports the worker healthy. Row locks serialize lifecycle transitions so
concurrent start/stop requests cannot interleave into an invalid state.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.deployment import Deployment
from app.repositories.deployment import DeploymentRepository
from app.repositories.model import ModelVersionRepository
from app.runtime import RuntimeAdapter, RuntimeRegistry, UnknownRuntimeError
from app.schemas.deployment import (
    DeploymentCreate,
    DeploymentRead,
    DeploymentStatus,
)

INTERRUPTED_REASON = "control plane restarted during a deployment transition"


class DeploymentNotFoundError(Exception):
    def __init__(self, deployment_id: int):
        super().__init__(f"deployment not found: {deployment_id}")
        self.deployment_id = deployment_id


class DeploymentVersionNotFoundError(Exception):
    def __init__(self, version_id: int):
        super().__init__(f"model version not found: {version_id}")
        self.version_id = version_id


class DuplicateDeploymentError(Exception):
    def __init__(self, name: str):
        super().__init__(f"deployment already exists: {name}")
        self.name = name


class InvalidTransitionError(Exception):
    def __init__(self, current: str, action: str):
        super().__init__(f"cannot {action} a deployment in state '{current}'")
        self.current = current
        self.action = action


class RuntimeStartFailedError(Exception):
    def __init__(self, reason: str):
        super().__init__(f"deployment did not become ready: {reason}")
        self.reason = reason


@dataclass(frozen=True)
class LifecycleResult:
    deployment: DeploymentRead
    in_progress: bool = False


class DeploymentService:
    def __init__(self, session: AsyncSession, runtimes: RuntimeRegistry):
        self.session = session
        self.runtimes = runtimes
        self.repo = DeploymentRepository(session)
        self.versions = ModelVersionRepository(session)

    @staticmethod
    def _read(entry: Deployment) -> DeploymentRead:
        return DeploymentRead.model_validate(entry)

    @staticmethod
    def _validate_endpoint(endpoint: str) -> str:
        value = endpoint.strip()
        if not value:
            raise ValueError("worker_endpoint must not be blank")
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("worker_endpoint must be an absolute http(s) URL")
        if parts.username or parts.password:
            raise ValueError("worker_endpoint must not contain credentials")
        if parts.query or parts.fragment:
            raise ValueError("worker_endpoint must not contain a query or fragment")
        return value.rstrip("/")

    def _adapter(self, runtime: str) -> RuntimeAdapter:
        try:
            return self.runtimes.get(runtime)
        except UnknownRuntimeError as exc:
            raise ValueError(str(exc))

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    async def create(self, data: DeploymentCreate) -> DeploymentRead:
        name = data.name.strip()
        if not name:
            raise ValueError("name must not be blank")
        endpoint = self._validate_endpoint(data.worker_endpoint)
        self._adapter(data.runtime)

        version = await self.versions.get_by_id(data.model_version_id)
        if version is None:
            raise DeploymentVersionNotFoundError(data.model_version_id)
        if await self.repo.get_by_name(name) is not None:
            raise DuplicateDeploymentError(name)

        try:
            entry = await self.repo.create(
                name=name,
                model_version_id=data.model_version_id,
                runtime=data.runtime,
                worker_endpoint=endpoint,
                runtime_config=data.runtime_config,
            )
        except IntegrityError:
            # Lost a race with a duplicate name or with the version being
            # deleted; the database constraint, not a check-then-insert, is
            # the source of truth.
            await self.session.rollback()
            if await self.repo.get_by_name(name) is not None:
                raise DuplicateDeploymentError(name)
            raise DeploymentVersionNotFoundError(data.model_version_id)
        return self._read(entry)

    async def list(
        self,
        limit: int = 100,
        offset: int = 0,
        model_version_id: int | None = None,
        observed_state: str | None = None,
    ) -> list[DeploymentRead]:
        entries = await self.repo.list(limit, offset, model_version_id, observed_state)
        return [self._read(entry) for entry in entries]

    async def _get(self, deployment_id: int) -> Deployment:
        entry = await self.repo.get(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        return entry

    async def get(self, deployment_id: int) -> DeploymentRead:
        return self._read(await self._get(deployment_id))

    async def status(self, deployment_id: int) -> DeploymentStatus:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        adapter = self._adapter(entry.runtime)
        health = await adapter.check_health(entry.worker_endpoint)

        # Observed state must not keep claiming READY after the worker dies.
        # A live status probe reconciles that, before reporting.
        if entry.observed_state == "ready" and not health.healthy:
            entry.observed_state = "failed"
            entry.failure_reason = health.reason or "worker is unhealthy"
            entry.last_health_check_at = self._now()
            await self.repo.save(entry)
        elif entry.observed_state == "ready":
            entry.last_health_check_at = self._now()
            await self.repo.save(entry)

        return DeploymentStatus(
            id=entry.id,
            desired_state=entry.desired_state,
            observed_state=entry.observed_state,
            worker_endpoint=entry.worker_endpoint,
            worker_healthy=health.healthy,
            health_error=health.reason,
            last_health_check_at=entry.last_health_check_at,
            failure_reason=entry.failure_reason,
        )

    async def start(self, deployment_id: int) -> LifecycleResult:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)

        if entry.observed_state == "starting":
            return LifecycleResult(self._read(entry), in_progress=True)
        if entry.observed_state == "stopping":
            raise InvalidTransitionError(entry.observed_state, "start")

        adapter = self._adapter(entry.runtime)

        if entry.observed_state == "ready":
            # Idempotent start: confirm the worker still answers before
            # restating READY.
            health = await adapter.check_health(entry.worker_endpoint)
            entry.last_health_check_at = self._now()
            if health.healthy:
                await self.repo.save(entry)
                return LifecycleResult(self._read(entry))
            entry.observed_state = "failed"
            entry.failure_reason = health.reason or "worker is unhealthy"
            await self.repo.save(entry)
            raise RuntimeStartFailedError(entry.failure_reason or "unhealthy")

        # pending | stopped | failed -> starting. Committing STARTING before
        # the probe releases the row lock for the wait and makes an
        # interrupted start recoverable after a restart.
        entry.observed_state = "starting"
        entry.desired_state = "ready"
        entry.failure_reason = None
        await self.repo.save(entry)

        health = await adapter.start(entry.worker_endpoint, entry.runtime_config)

        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        if entry.observed_state != "starting":
            return LifecycleResult(self._read(entry), in_progress=True)

        entry.last_health_check_at = self._now()
        if health.healthy:
            entry.observed_state = "ready"
            entry.failure_reason = None
            await self.repo.save(entry)
            return LifecycleResult(self._read(entry))

        entry.observed_state = "failed"
        entry.failure_reason = health.reason or "worker did not become healthy"
        await self.repo.save(entry)
        raise RuntimeStartFailedError(entry.failure_reason or "unhealthy")

    async def stop(self, deployment_id: int) -> LifecycleResult:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)

        if entry.observed_state == "stopping":
            return LifecycleResult(self._read(entry), in_progress=True)
        if entry.observed_state == "stopped":
            if entry.desired_state != "stopped":
                entry.desired_state = "stopped"
                await self.repo.save(entry)
            return LifecycleResult(self._read(entry))
        if entry.observed_state != "ready":
            raise InvalidTransitionError(entry.observed_state, "stop")

        entry.observed_state = "stopping"
        entry.desired_state = "stopped"
        await self.repo.save(entry)

        adapter = self._adapter(entry.runtime)
        await adapter.stop(entry.worker_endpoint)

        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        if entry.observed_state != "stopping":
            return LifecycleResult(self._read(entry), in_progress=True)
        entry.observed_state = "stopped"
        entry.failure_reason = None
        await self.repo.save(entry)
        return LifecycleResult(self._read(entry))

    async def delete(self, deployment_id: int) -> None:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        if entry.observed_state in {"ready", "starting", "stopping"}:
            raise InvalidTransitionError(entry.observed_state, "delete")
        await self.repo.delete(entry)

    async def recover_interrupted(self, reason: str = INTERRUPTED_REASON) -> int:
        return await self.repo.fail_interrupted(reason)
