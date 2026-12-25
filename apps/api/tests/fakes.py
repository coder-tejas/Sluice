from app.runtime import RuntimeCapabilities, WorkerHealth


class FakeRuntime:
    """Deterministic runtime double: records lifecycle calls, no network."""

    name = "llama_cpp_external"
    manages_processes = False
    capabilities = RuntimeCapabilities(
        tasks=frozenset({"text-generation", "embeddings"}),
        artifact_formats=frozenset({"gguf"}),
        protocols=frozenset({"openai_chat_completions", "openai_embeddings"}),
        hardware=frozenset({"cpu"}),
    )

    def __init__(self, health: WorkerHealth | None = None):
        self.health = health or WorkerHealth(True)
        self.starts: list[tuple[str, dict]] = []
        self.stops: list[str] = []
        self.closed = False

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        return None

    async def check_health(self, endpoint: str) -> WorkerHealth:
        return self.health

    async def start(self, endpoint: str, config: dict) -> WorkerHealth:
        self.starts.append((endpoint, config))
        return self.health

    async def stop(self, endpoint: str) -> None:
        self.stops.append(endpoint)

    async def aclose(self) -> None:
        self.closed = True


class FakeManagedRuntime(FakeRuntime):
    name = "llama_cpp_managed"
    manages_processes = True

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        from app.runtime.managed import LlamaCppManagedRuntime

        LlamaCppManagedRuntime.validate_config(
            self, config, task=task, artifact_format=artifact_format
        )
