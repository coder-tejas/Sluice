"""Runtime adapters used by deployment lifecycle operations.

An adapter owns the semantics it can actually honour. A runtime that does not
manage processes must never claim it started or stopped one: it can only
verify that an externally managed worker is reachable and healthy.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class WorkerHealth:
    healthy: bool
    reason: str | None = None


class RuntimeAdapter(Protocol):
    name: str
    #: True only when this adapter launches and terminates the worker process.
    manages_processes: bool

    async def check_health(self, endpoint: str) -> WorkerHealth:
        """Probe a worker endpoint without changing deployment state."""

    async def start(self, endpoint: str, config: dict) -> WorkerHealth:
        """Bring the worker up (or attach to it) and report readiness."""

    async def stop(self, endpoint: str) -> None:
        """Release the worker from this deployment, if the runtime can."""

    async def aclose(self) -> None:
        """Release adapter resources (HTTP clients, process handles)."""
