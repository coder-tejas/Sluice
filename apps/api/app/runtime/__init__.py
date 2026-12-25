from app.runtime.base import RuntimeAdapter, RuntimeCapabilities, WorkerHealth
from app.runtime.llama_cpp import LlamaCppExternalRuntime
from app.runtime.managed import LlamaCppManagedRuntime, VllmRuntime

__all__ = [
    "LlamaCppExternalRuntime",
    "LlamaCppManagedRuntime",
    "RuntimeAdapter",
    "RuntimeCapabilities",
    "RuntimeRegistry",
    "UnknownRuntimeError",
    "VllmRuntime",
    "WorkerHealth",
    "build_runtimes",
]


class UnknownRuntimeError(Exception):
    def __init__(self, name: str):
        super().__init__(f"unsupported deployment runtime: {name}")
        self.name = name


class RuntimeRegistry:
    def __init__(self, adapters: list[RuntimeAdapter]):
        self.adapters = {adapter.name: adapter for adapter in adapters}

    def get(self, name: str) -> RuntimeAdapter:
        adapter = self.adapters.get(name)
        if adapter is None:
            raise UnknownRuntimeError(name)
        return adapter

    async def aclose(self) -> None:
        for adapter in self.adapters.values():
            await adapter.aclose()


def build_runtimes(
    timeout: float, internal_token: str = "", start_timeout: float = 600.0
) -> RuntimeRegistry:
    return RuntimeRegistry(
        [
            LlamaCppExternalRuntime(timeout=timeout),
            LlamaCppManagedRuntime(
                timeout=timeout,
                start_timeout=start_timeout,
                internal_token=internal_token,
            ),
            VllmRuntime(
                timeout=timeout,
                start_timeout=start_timeout,
                internal_token=internal_token,
            ),
        ]
    )
