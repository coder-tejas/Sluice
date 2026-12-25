"""Runtime adapters used by deployment lifecycle operations.

An adapter owns the semantics it can actually honour. A runtime that does not
manage processes must never claim it started or stopped one: it can only
verify that an externally managed worker is reachable and healthy.

Capabilities are explicit declarations, not guesses: they describe what this
adapter has been implemented and verified to accept.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class WorkerHealth:
    healthy: bool
    reason: str | None = None


@dataclass(frozen=True)
class RuntimeCapabilities:
    tasks: frozenset[str]
    artifact_formats: frozenset[str]
    protocols: frozenset[str]
    hardware: frozenset[str]
    bundle_artifacts: bool = False
    supports_streaming: bool = True
    supports_batch: bool = True
    config_schema: dict[str, Any] = field(default_factory=dict)

    def supports(self, *, task: str, artifact_format: str) -> bool:
        return task in self.tasks and artifact_format in self.artifact_formats


class RuntimeAdapter(Protocol):
    name: str
    #: True only when this adapter launches and terminates the worker process.
    manages_processes: bool
    capabilities: RuntimeCapabilities

    async def check_health(self, endpoint: str) -> WorkerHealth:
        """Probe a worker endpoint without changing deployment state."""

    async def start(self, endpoint: str, config: dict) -> WorkerHealth:
        """Bring the worker up (or attach to it) and report readiness."""

    async def stop(self, endpoint: str) -> None:
        """Release the worker from this deployment, if the runtime can."""

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        """Validate runtime-specific configuration before a deployment is stored."""

    async def aclose(self) -> None:
        """Release adapter resources (HTTP clients, process handles)."""
