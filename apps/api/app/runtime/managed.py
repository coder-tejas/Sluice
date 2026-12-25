"""Managed worker-agent runtimes.

The control plane never launches model processes itself. It sends a materialize
request to a worker agent, which downloads and verifies the artifact, starts the
runtime, and reports readiness. The deployment endpoint is the worker agent,
which proxies inference to the managed runtime process.
"""

from typing import Any

import httpx

from app.runtime.base import RuntimeCapabilities, WorkerHealth


class ManagedRuntimeError(Exception):
    pass


def _require_int(config: dict, key: str, *, minimum: int, maximum: int) -> None:
    value = config.get(key)
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"runtime_config.{key} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(
            f"runtime_config.{key} must be between {minimum} and {maximum}"
        )


def _require_bool(config: dict, key: str) -> None:
    if key in config and not isinstance(config[key], bool):
        raise ValueError(f"runtime_config.{key} must be a boolean")


def _require_string(config: dict, key: str, *, choices: set[str] | None = None) -> None:
    value = config.get(key)
    if value is None:
        return
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"runtime_config.{key} must be a non-empty string")
    if choices and value not in choices:
        raise ValueError(
            f"runtime_config.{key} must be one of: {', '.join(sorted(choices))}"
        )


def _reject_unknown(config: dict, allowed: set[str]) -> None:
    unknown = sorted(set(config) - allowed)
    if unknown:
        raise ValueError(f"unsupported runtime_config keys: {', '.join(unknown)}")


class ManagedRuntimeAdapter:
    """Runtime adapter for a worker agent that owns one model process."""

    name = ""
    manages_processes = True
    capabilities: RuntimeCapabilities

    def __init__(
        self,
        *,
        timeout: float = 5.0,
        start_timeout: float = 600.0,
        internal_token: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.timeout = timeout
        self.start_timeout = start_timeout
        self.internal_token = internal_token
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0)),
            transport=transport,
        )

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        raise NotImplementedError

    def _headers(self) -> dict[str, str]:
        return {"x-internal-token": self.internal_token} if self.internal_token else {}

    async def check_health(self, endpoint: str) -> WorkerHealth:
        try:
            response = await self.client.get(f"{endpoint.rstrip('/')}/health")
        except httpx.TimeoutException:
            return WorkerHealth(False, f"health check timed out after {self.timeout}s")
        except httpx.HTTPError as exc:
            return WorkerHealth(False, f"worker unreachable: {type(exc).__name__}")
        if response.status_code == 200:
            return WorkerHealth(True)
        if response.status_code == 503:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = None
            return WorkerHealth(False, detail or "managed runtime is not ready")
        return WorkerHealth(
            False, f"worker health returned HTTP {response.status_code}"
        )

    async def start(self, endpoint: str, config: dict) -> WorkerHealth:
        try:
            response = await self.client.post(
                f"{endpoint.rstrip('/')}/internal/start",
                json=config,
                headers=self._headers(),
                timeout=self.start_timeout,
            )
        except httpx.TimeoutException:
            return WorkerHealth(False, f"runtime start timed out after {self.timeout}s")
        except httpx.HTTPError as exc:
            return WorkerHealth(False, f"worker unreachable: {type(exc).__name__}")
        if response.status_code == 200:
            return WorkerHealth(True)
        try:
            body = response.json()
            detail = body.get("detail") or body.get("error") or body
        except ValueError:
            detail = response.text or f"HTTP {response.status_code}"
        return WorkerHealth(False, f"managed runtime start failed: {detail}")

    async def stop(self, endpoint: str) -> None:
        try:
            await self.client.post(
                f"{endpoint.rstrip('/')}/internal/stop",
                headers=self._headers(),
            )
        except httpx.HTTPError:
            # Stopping is idempotent from the control plane's perspective; a
            # dead worker has already released its resources.
            return

    async def aclose(self) -> None:
        await self.client.aclose()


class LlamaCppManagedRuntime(ManagedRuntimeAdapter):
    name = "llama_cpp_managed"
    capabilities = RuntimeCapabilities(
        tasks=frozenset({"text-generation", "embeddings"}),
        artifact_formats=frozenset({"gguf"}),
        protocols=frozenset({"openai_chat_completions", "openai_embeddings"}),
        hardware=frozenset({"cpu"}),
        bundle_artifacts=False,
        supports_streaming=True,
        supports_batch=True,
        config_schema={
            "upstream_model": {"type": "string"},
            "ctx_size": {"type": "integer", "minimum": 128, "maximum": 131072},
            "threads": {"type": "integer", "minimum": 1, "maximum": 256},
            "parallel": {"type": "integer", "minimum": 1, "maximum": 64},
            "capabilities": {"type": "array", "items": ["chat", "embeddings"]},
        },
    )

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        allowed = {"upstream_model", "ctx_size", "threads", "parallel", "capabilities"}
        _reject_unknown(config, allowed)
        _require_string(config, "upstream_model")
        _require_int(config, "ctx_size", minimum=128, maximum=131072)
        _require_int(config, "threads", minimum=1, maximum=256)
        _require_int(config, "parallel", minimum=1, maximum=64)


class VllmRuntime(ManagedRuntimeAdapter):
    name = "vllm"
    capabilities = RuntimeCapabilities(
        tasks=frozenset({"text-generation", "embeddings"}),
        artifact_formats=frozenset({"safetensors", "hf_bundle"}),
        protocols=frozenset({"openai_chat_completions", "openai_embeddings"}),
        hardware=frozenset({"cuda"}),
        bundle_artifacts=True,
        supports_streaming=True,
        supports_batch=True,
        config_schema={
            "upstream_model": {"type": "string"},
            "max_model_len": {"type": "integer", "minimum": 128, "maximum": 262144},
            "gpu_memory_utilization": {
                "type": "number",
                "minimum": 0.05,
                "maximum": 0.98,
            },
            "dtype": {
                "type": "string",
                "enum": ["auto", "float16", "bfloat16", "half"],
            },
            "tensor_parallel_size": {"type": "integer", "minimum": 1, "maximum": 64},
            "max_num_seqs": {"type": "integer", "minimum": 1, "maximum": 4096},
            "quantization": {"type": "string", "enum": ["awq", "gptq", "fp8"]},
            "capabilities": {"type": "array", "items": ["chat", "embeddings"]},
        },
    )

    def validate_config(self, config: dict, *, task: str, artifact_format: str) -> None:
        allowed = {
            "upstream_model",
            "max_model_len",
            "gpu_memory_utilization",
            "dtype",
            "tensor_parallel_size",
            "max_num_seqs",
            "quantization",
            "capabilities",
        }
        _reject_unknown(config, allowed)
        _require_string(config, "upstream_model")
        _require_string(
            config, "dtype", choices={"auto", "float16", "bfloat16", "half"}
        )
        _require_string(config, "quantization", choices={"awq", "gptq", "fp8"})
        _require_int(config, "max_model_len", minimum=128, maximum=262144)
        _require_int(config, "tensor_parallel_size", minimum=1, maximum=64)
        _require_int(config, "max_num_seqs", minimum=1, maximum=4096)
        utilization = config.get("gpu_memory_utilization")
        if utilization is not None:
            if isinstance(utilization, bool) or not isinstance(
                utilization, (int, float)
            ):
                raise ValueError(
                    "runtime_config.gpu_memory_utilization must be a number"
                )
            if not 0.05 <= float(utilization) <= 0.98:
                raise ValueError(
                    "runtime_config.gpu_memory_utilization must be between 0.05 and 0.98"
                )
        if config.get("trust_remote_code") is not None:
            raise ValueError("runtime_config.trust_remote_code is not supported")

    async def check_health(self, endpoint: str) -> WorkerHealth:
        health = await super().check_health(endpoint)
        if health.healthy:
            return health
        return health

    async def start(self, endpoint: str, config: dict) -> WorkerHealth:
        return await super().start(endpoint, config)

    def start_argv(self, model_path: str, port: int, config: dict) -> list[str]:
        import os

        argv = [
            os.environ.get("SLUICE_VLLM_BIN", "vllm"),
            "serve",
            model_path,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
        mapping: list[tuple[str, str]] = [
            ("upstream_model", "--served-model-name"),
            ("max_model_len", "--max-model-len"),
            ("gpu_memory_utilization", "--gpu-memory-utilization"),
            ("dtype", "--dtype"),
            ("tensor_parallel_size", "--tensor-parallel-size"),
            ("max_num_seqs", "--max-num-seqs"),
            ("quantization", "--quantization"),
        ]
        for key, flag in mapping:
            value: Any = config.get(key)
            if value is not None:
                argv.extend([flag, str(value)])
        return argv
