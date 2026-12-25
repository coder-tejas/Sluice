"""Deployment lifecycle.

Desired state records operator intent; observed state records what Sluice has
actually verified. A deployment becomes READY only after the runtime adapter
reports the worker healthy. Row locks serialize lifecycle transitions so
concurrent start/stop requests cannot interleave into an invalid state.
"""

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import wraps

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.metrics import ApiMetrics
from app.models.artifact import Artifact
from app.models.deployment import Deployment
from app.models.model import Model
from app.models.model_version import ModelVersion
from app.repositories.deployment import DeploymentRepository
from app.repositories.model import ModelVersionRepository
from app.runtime import RuntimeAdapter, RuntimeRegistry, UnknownRuntimeError
from app.schemas.deployment import (
    DeploymentCreate,
    DeploymentRead,
    DeploymentStatus,
)
from app.services.capabilities import deployment_capabilities
from app.services.endpoint import validate_worker_endpoint

INTERRUPTED_REASON = "control plane restarted during a deployment transition"
CAPABILITY_PROTOCOLS = {
    "chat": "openai_chat_completions",
    "embeddings": "openai_embeddings",
}
TASK_OPERATIONS = {
    "text-generation": {"chat"},
    "embeddings": {"embeddings"},
}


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


def _track(operation: str):
    def decorator(fn):
        @wraps(fn)
        async def wrapper(self, *args, **kwargs):
            if self.metrics is None:
                return await fn(self, *args, **kwargs)
            started = time.monotonic()
            outcome = "success"
            try:
                return await fn(self, *args, **kwargs)
            except Exception:
                outcome = "error"
                await self.session.rollback()
                raise
            finally:
                self.metrics.deployment_operations.labels(
                    operation=operation, outcome=outcome
                ).inc()
                self.metrics.deployment_operation_duration.labels(
                    operation=operation
                ).observe(time.monotonic() - started)

        return wrapper

    return decorator


class DeploymentService:
    def __init__(
        self,
        session: AsyncSession,
        runtimes: RuntimeRegistry,
        metrics: ApiMetrics | None = None,
    ):
        self.session = session
        self.runtimes = runtimes
        self.metrics = metrics
        self.repo = DeploymentRepository(session)
        self.versions = ModelVersionRepository(session)

    @staticmethod
    def _read(entry: Deployment) -> DeploymentRead:
        return DeploymentRead.model_validate(entry)

    def _adapter(self, runtime: str) -> RuntimeAdapter:
        try:
            return self.runtimes.get(runtime)
        except UnknownRuntimeError as exc:
            raise ValueError(str(exc))

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @_track("create")
    async def create(self, data: DeploymentCreate) -> DeploymentRead:
        name = data.name.strip()
        if not name:
            raise ValueError("name must not be blank")
        endpoint = validate_worker_endpoint(data.worker_endpoint)
        capabilities = deployment_capabilities(data.runtime_config)
        adapter = self._adapter(data.runtime)

        version = await self.versions.get_by_id(data.model_version_id)
        if version is None:
            raise DeploymentVersionNotFoundError(data.model_version_id)
        model = await self.session.get(Model, version.model_id)
        if model is None:
            raise DeploymentVersionNotFoundError(data.model_version_id)

        artifact = None
        if version.artifact_id is not None:
            artifact = await self.session.get(Artifact, version.artifact_id)
            if artifact is None or artifact.status != "ready":
                raise ValueError("artifact is not ready for deployment")
            if artifact.kind == "bundle" and not adapter.capabilities.bundle_artifacts:
                raise ValueError(
                    f"runtime {adapter.name} does not support bundle artifacts"
                )
        if adapter.manages_processes and artifact is None:
            raise ValueError(
                f"runtime {adapter.name} requires a model version with a ready artifact"
            )
        adapter.validate_config(
            data.runtime_config,
            task=model.task,
            artifact_format=version.artifact_format,
        )

        runtime_capabilities = adapter.capabilities
        if not runtime_capabilities.supports(
            task=model.task, artifact_format=version.artifact_format
        ):
            raise ValueError(
                f"runtime {adapter.name} does not support task "
                f"'{model.task}' with artifact format "
                f"'{version.artifact_format}'"
            )
        for capability in capabilities:
            protocol = CAPABILITY_PROTOCOLS[capability]
            if protocol not in runtime_capabilities.protocols:
                raise ValueError(
                    f"runtime {adapter.name} does not support {capability} inference"
                )
        required_operations = TASK_OPERATIONS.get(model.task, set())
        if not required_operations.issubset(capabilities):
            raise ValueError(
                f"task '{model.task}' requires deployment capabilities: "
                + ", ".join(sorted(required_operations))
            )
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
        if self.metrics is not None:
            self.metrics.deployment_transitions.labels(
                from_state="none", to_state="pending"
            ).inc()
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

    @_track("status")
    async def status(self, deployment_id: int) -> DeploymentStatus:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        adapter = self._adapter(entry.runtime)
        health = await self._probe(adapter, entry.worker_endpoint)

        # Observed state must not keep claiming READY after the worker dies.
        # A live status probe reconciles that, before reporting.
        if entry.observed_state == "ready" and not health.healthy:
            self._transition(entry, "failed")
            entry.failure_reason = health.reason or "worker is unhealthy"
            entry.last_health_check_at = self._now()
            await self.repo.save(entry)
        elif entry.observed_state == "ready":
            entry.last_health_check_at = self._now()
            await self.repo.save(entry)

        result = DeploymentStatus(
            id=entry.id,
            desired_state=entry.desired_state,
            observed_state=entry.observed_state,
            worker_endpoint=entry.worker_endpoint,
            worker_healthy=health.healthy,
            health_error=health.reason,
            last_health_check_at=entry.last_health_check_at,
            failure_reason=entry.failure_reason,
        )
        await self.session.rollback()
        return result

    @_track("start")
    async def start(self, deployment_id: int) -> LifecycleResult:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)

        if entry.observed_state == "starting":
            result = LifecycleResult(self._read(entry), in_progress=True)
            await self.session.rollback()
            return result
        if entry.observed_state == "stopping":
            raise InvalidTransitionError(entry.observed_state, "start")

        adapter = self._adapter(entry.runtime)

        if entry.observed_state == "ready":
            # Idempotent start: confirm the worker still answers before
            # restating READY.
            health = await self._probe(adapter, entry.worker_endpoint)
            entry.last_health_check_at = self._now()
            if health.healthy:
                await self.repo.save(entry)
                return LifecycleResult(self._read(entry))
            self._transition(entry, "failed")
            entry.failure_reason = health.reason or "worker is unhealthy"
            await self.repo.save(entry)
            raise RuntimeStartFailedError(entry.failure_reason or "unhealthy")

        # pending | stopped | failed -> starting. Committing STARTING before
        # the probe releases the row lock for the wait and makes an
        # interrupted start recoverable after a restart.
        self._transition(entry, "starting", desired="ready")
        entry.failure_reason = None
        await self.repo.save(entry)

        start_config = await self._start_config(entry, adapter)
        health = await self._start_worker(adapter, entry.worker_endpoint, start_config)

        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        if entry.observed_state != "starting":
            result = LifecycleResult(self._read(entry), in_progress=True)
            await self.session.rollback()
            return result

        entry.last_health_check_at = self._now()
        if health.healthy:
            self._transition(entry, "ready")
            entry.failure_reason = None
            await self.repo.save(entry)
            return LifecycleResult(self._read(entry))

        self._transition(entry, "failed")
        entry.failure_reason = health.reason or "worker did not become healthy"
        await self.repo.save(entry)
        raise RuntimeStartFailedError(entry.failure_reason or "unhealthy")

    @_track("stop")
    async def stop(self, deployment_id: int) -> LifecycleResult:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)

        if entry.observed_state == "stopping":
            result = LifecycleResult(self._read(entry), in_progress=True)
            await self.session.rollback()
            return result
        if entry.observed_state == "stopped":
            if entry.desired_state != "stopped":
                entry.desired_state = "stopped"
                await self.repo.save(entry)
            result = LifecycleResult(self._read(entry))
            await self.session.rollback()
            return result
        if entry.observed_state != "ready":
            raise InvalidTransitionError(entry.observed_state, "stop")

        self._transition(entry, "stopping", desired="stopped")
        await self.repo.save(entry)

        adapter = self._adapter(entry.runtime)
        await adapter.stop(entry.worker_endpoint)

        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        if entry.observed_state != "stopping":
            return LifecycleResult(self._read(entry), in_progress=True)
        self._transition(entry, "stopped")
        entry.failure_reason = None
        await self.repo.save(entry)
        return LifecycleResult(self._read(entry))

    @_track("delete")
    async def delete(self, deployment_id: int) -> None:
        entry = await self.repo.get_for_update(deployment_id)
        if entry is None:
            raise DeploymentNotFoundError(deployment_id)
        if entry.observed_state in {"ready", "starting", "stopping"}:
            raise InvalidTransitionError(entry.observed_state, "delete")
        await self.repo.delete(entry)

    async def recover_interrupted(self, reason: str = INTERRUPTED_REASON) -> int:
        return await self.repo.fail_interrupted(reason)

    def _transition(
        self, entry: Deployment, observed: str, desired: str | None = None
    ) -> None:
        previous = entry.observed_state
        entry.observed_state = observed
        if desired is not None:
            entry.desired_state = desired
        if self.metrics is not None and previous != observed:
            self.metrics.deployment_transitions.labels(
                from_state=previous, to_state=observed
            ).inc()

    def _record_health(self, adapter: RuntimeAdapter, healthy: bool) -> None:
        if self.metrics is None:
            return
        outcome = "healthy" if healthy else "unhealthy"
        self.metrics.deployment_health_checks.labels(
            runtime=adapter.name, outcome=outcome
        ).inc()
        if not healthy:
            self.metrics.deployment_health_check_failures.labels(
                runtime=adapter.name
            ).inc()

    async def _probe(self, adapter: RuntimeAdapter, endpoint: str):
        if self.metrics is None:
            return await adapter.check_health(endpoint)
        started = time.monotonic()
        try:
            health = await adapter.check_health(endpoint)
        except Exception:
            self.metrics.deployment_health_check_failures.labels(
                runtime=adapter.name
            ).inc()
            raise
        finally:
            self.metrics.deployment_health_check_duration.labels(
                runtime=adapter.name
            ).observe(time.monotonic() - started)
        self._record_health(adapter, health.healthy)
        return health

    async def _start_config(self, entry: Deployment, adapter: RuntimeAdapter) -> dict:
        if not adapter.manages_processes:
            return dict(entry.runtime_config)
        version = await self.session.get(ModelVersion, entry.model_version_id)
        if version is None or version.artifact_id is None:
            raise ValueError("managed runtime deployment has no model artifact")
        artifact = await self.session.get(Artifact, version.artifact_id)
        if artifact is None or artifact.status != "ready":
            raise ValueError("managed runtime artifact is not ready")
        model = await self.session.get(Model, version.model_id)
        if model is None:
            raise ValueError("managed runtime model not found")
        return {
            "deployment_id": entry.id,
            "artifact_id": artifact.id,
            "artifact_format": artifact.artifact_format,
            "artifact_manifest": [
                {
                    "path": item["path"],
                    "size_bytes": item["size_bytes"],
                    "sha256": item["sha256"],
                }
                for item in artifact.manifest
            ],
            "model_name": model.slug,
            "model_task": model.task,
            "runtime": entry.runtime,
            "runtime_config": dict(entry.runtime_config),
        }

    async def _start_worker(self, adapter: RuntimeAdapter, endpoint: str, config: dict):
        started = time.monotonic()
        outcome = "success"
        try:
            health = await adapter.start(endpoint, config)
        except Exception:
            outcome = "error"
            if self.metrics is not None:
                self.metrics.runtime_starts.labels(
                    runtime=adapter.name, outcome="error"
                ).inc()
                self.metrics.runtime_start_duration.labels(
                    runtime=adapter.name, outcome="error"
                ).observe(time.monotonic() - started)
            raise
        if not health.healthy:
            outcome = "unhealthy"
        if self.metrics is not None:
            self.metrics.runtime_starts.labels(
                runtime=adapter.name, outcome=outcome
            ).inc()
            self.metrics.runtime_start_duration.labels(
                runtime=adapter.name, outcome=outcome
            ).observe(time.monotonic() - started)
            self.metrics.deployment_health_check_duration.labels(
                runtime=adapter.name
            ).observe(time.monotonic() - started)
        self._record_health(adapter, health.healthy)
        return health
