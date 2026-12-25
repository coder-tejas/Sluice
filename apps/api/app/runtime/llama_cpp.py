"""llama.cpp runtime connected through its HTTP API.

The worker process is managed outside Sluice (Docker Compose locally, a pod or
VM in production), so this adapter is deliberately an *external* runtime: it
validates the endpoint and probes `/health`, but it never starts or kills a
process. Deployment start/stop therefore governs Sluice's association with a
worker, not the worker's lifetime.
"""

import httpx

from app.runtime.base import RuntimeCapabilities, WorkerHealth


class LlamaCppExternalRuntime:
    name = "llama_cpp_external"
    manages_processes = False
    capabilities = RuntimeCapabilities(
        tasks=frozenset({"text-generation", "embeddings"}),
        artifact_formats=frozenset({"gguf"}),
        protocols=frozenset({"openai_chat_completions", "openai_embeddings"}),
        # Verified locally on CPU. Upstream supports GPU, but Sluice has not
        # validated GPU workers, so the declaration stays honest.
        hardware=frozenset({"cpu"}),
    )

    def __init__(
        self,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.timeout = timeout
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0)),
            transport=transport,
        )

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        return None

    async def check_health(self, endpoint: str) -> WorkerHealth:
        url = f"{endpoint.rstrip('/')}/health"
        try:
            response = await self.client.get(url)
        except httpx.TimeoutException:
            return WorkerHealth(False, f"health check timed out after {self.timeout}s")
        except httpx.HTTPError as exc:
            return WorkerHealth(False, f"worker unreachable: {type(exc).__name__}")
        if response.status_code == 200:
            return WorkerHealth(True)
        if response.status_code == 503:
            return WorkerHealth(False, "worker is still loading the model")
        return WorkerHealth(
            False, f"worker health returned HTTP {response.status_code}"
        )

    async def start(self, endpoint: str, config: dict) -> WorkerHealth:
        # External workers must already be running; readiness is observed, not
        # fabricated. config is accepted for interface parity with future
        # process-managing runtimes.
        return await self.check_health(endpoint)

    async def stop(self, endpoint: str) -> None:
        # Nothing to terminate: the process belongs to the operator. Sluice
        # stops routing to the endpoint when the deployment leaves READY.
        return None

    async def aclose(self) -> None:
        await self.client.aclose()
