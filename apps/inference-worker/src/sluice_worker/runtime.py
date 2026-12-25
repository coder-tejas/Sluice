"""Managed runtime process supervision and lifecycle state for one worker."""

import asyncio
import os
import shutil
import signal
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from sluice_worker.cache import (
    ArtifactCache,
    CacheError,
    ManifestError,
    validate_manifest,
)
from sluice_worker.config import WorkerSettings

ALLOWED_RUNTIMES = frozenset({"llama_cpp_managed", "vllm"})
LLAMA_CONFIG_KEYS = {
    "upstream_model",
    "ctx_size",
    "threads",
    "parallel",
    "capabilities",
}
VLLM_CONFIG_KEYS = {
    "upstream_model",
    "max_model_len",
    "gpu_memory_utilization",
    "dtype",
    "tensor_parallel_size",
    "max_num_seqs",
    "quantization",
    "capabilities",
}


class RuntimeManagerError(Exception):
    def __init__(self, detail: str, status_code: int = 500):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class RuntimeConflictError(RuntimeManagerError):
    def __init__(self, detail: str):
        super().__init__(detail, 409)


class RuntimeStartError(RuntimeManagerError):
    def __init__(self, detail: str):
        super().__init__(detail, 500)


@dataclass
class ActiveRuntime:
    deployment_id: int
    artifact_id: int
    runtime: str
    process: subprocess.Popen
    port: int
    upstream_model: str
    log_path: Path


def _require_int(config: dict, key: str, minimum: int, maximum: int) -> None:
    value = config.get(key)
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeManagerError(f"runtime_config.{key} must be an integer", 422)
    if not minimum <= value <= maximum:
        raise RuntimeManagerError(
            f"runtime_config.{key} must be between {minimum} and {maximum}", 422
        )


def _reject_unknown(config: dict, allowed: set[str]) -> None:
    unknown = sorted(set(config) - allowed)
    if unknown:
        raise RuntimeManagerError(
            f"unsupported runtime_config keys: {', '.join(unknown)}", 422
        )


def validate_runtime_config(runtime: str, config: Any) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise RuntimeManagerError("runtime_config must be an object", 422)
    if runtime == "llama_cpp_managed":
        _reject_unknown(config, LLAMA_CONFIG_KEYS)
        _require_int(config, "ctx_size", 128, 131072)
        _require_int(config, "threads", 1, 256)
        _require_int(config, "parallel", 1, 64)
    elif runtime == "vllm":
        _reject_unknown(config, VLLM_CONFIG_KEYS)
        for key, low, high in (
            ("max_model_len", 128, 262144),
            ("tensor_parallel_size", 1, 64),
            ("max_num_seqs", 1, 4096),
        ):
            _require_int(config, key, low, high)
        utilization = config.get("gpu_memory_utilization")
        if utilization is not None:
            if isinstance(utilization, bool) or not isinstance(
                utilization, (int, float)
            ):
                raise RuntimeManagerError(
                    "runtime_config.gpu_memory_utilization must be a number", 422
                )
            if not 0.05 <= float(utilization) <= 0.98:
                raise RuntimeManagerError(
                    "runtime_config.gpu_memory_utilization must be between 0.05 and 0.98",
                    422,
                )
        if config.get("dtype") not in {None, "auto", "float16", "bfloat16", "half"}:
            raise RuntimeManagerError("runtime_config.dtype is invalid", 422)
        if config.get("quantization") not in {None, "awq", "gptq", "fp8"}:
            raise RuntimeManagerError("runtime_config.quantization is invalid", 422)
    else:
        raise RuntimeManagerError(f"unsupported managed runtime: {runtime}", 422)
    upstream = config.get("upstream_model")
    if upstream is not None and (
        not isinstance(upstream, str) or not upstream.strip() or len(upstream) > 255
    ):
        raise RuntimeManagerError("runtime_config.upstream_model is invalid", 422)
    capabilities = config.get("capabilities", ["chat"])
    if not isinstance(capabilities, list) or not capabilities:
        raise RuntimeManagerError("runtime_config.capabilities is invalid", 422)
    if any(item not in {"chat", "embeddings"} for item in capabilities):
        raise RuntimeManagerError("runtime_config.capabilities is invalid", 422)
    return config


def validate_start_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RuntimeManagerError("start payload must be an object", 422)
    deployment_id = payload.get("deployment_id")
    artifact_id = payload.get("artifact_id")
    for name, value in (("deployment_id", deployment_id), ("artifact_id", artifact_id)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise RuntimeManagerError(f"{name} must be a positive integer", 422)
    runtime = payload.get("runtime")
    if runtime not in ALLOWED_RUNTIMES:
        raise RuntimeManagerError(f"unsupported managed runtime: {runtime}", 422)
    format_name = payload.get("artifact_format")
    if not isinstance(format_name, str) or not format_name:
        raise RuntimeManagerError("artifact_format is required", 422)
    model_name = payload.get("model_name")
    if not isinstance(model_name, str) or not model_name.strip():
        raise RuntimeManagerError("model_name is required", 422)
    if len(model_name) > 255:
        raise RuntimeManagerError("model_name is too long", 422)
    task = payload.get("model_task")
    if task not in {"text-generation", "embeddings"}:
        raise RuntimeManagerError("model_task is invalid", 422)
    try:
        manifest = validate_manifest(payload.get("artifact_manifest"))
    except ManifestError as exc:
        raise RuntimeManagerError(
            exc.detail if hasattr(exc, "detail") else str(exc), 422
        )
    if runtime == "llama_cpp_managed":
        if format_name != "gguf" or len(manifest) != 1:
            raise RuntimeManagerError(
                "llama_cpp_managed requires a single gguf artifact", 422
            )
        if not manifest[0]["path"].lower().endswith(".gguf"):
            raise RuntimeManagerError(
                "llama_cpp_managed artifact must end in .gguf", 422
            )
    if runtime == "vllm" and format_name not in {"safetensors", "hf_bundle"}:
        raise RuntimeManagerError("vllm requires safetensors or hf_bundle", 422)
    config = validate_runtime_config(runtime, payload.get("runtime_config", {}))
    return {
        "deployment_id": deployment_id,
        "artifact_id": artifact_id,
        "artifact_format": format_name,
        "artifact_manifest": manifest,
        "model_name": model_name.strip(),
        "model_task": task,
        "runtime": runtime,
        "runtime_config": config,
    }


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def build_runtime_argv(
    runtime: str,
    *,
    binary: str,
    model_path: Path,
    port: int,
    model_name: str,
    config: dict[str, Any],
) -> list[str]:
    upstream = config.get("upstream_model") or model_name
    if runtime == "llama_cpp_managed":
        argv = [
            binary,
            "-m",
            str(model_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--alias",
            str(upstream),
        ]
        mapping = [
            ("ctx_size", "--ctx-size"),
            ("threads", "--threads"),
            ("parallel", "--parallel"),
        ]
        for key, flag in mapping:
            if config.get(key) is not None:
                argv.extend([flag, str(config[key])])
        capabilities = config.get("capabilities", ["chat"])
        if "embeddings" in capabilities:
            argv.extend(["--embeddings", "--pooling", "mean"])
        return argv
    argv = [
        binary,
        "serve",
        str(model_path),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--served-model-name",
        str(upstream),
    ]
    mapping = [
        ("max_model_len", "--max-model-len"),
        ("gpu_memory_utilization", "--gpu-memory-utilization"),
        ("dtype", "--dtype"),
        ("tensor_parallel_size", "--tensor-parallel-size"),
        ("max_num_seqs", "--max-num-seqs"),
        ("quantization", "--quantization"),
    ]
    for key, flag in mapping:
        if config.get(key) is not None:
            argv.extend([flag, str(config[key])])
    return argv


class RuntimeManager:
    def __init__(
        self,
        settings: WorkerSettings,
        cache: ArtifactCache,
        *,
        control_transport: httpx.AsyncBaseTransport | None = None,
        health_interval: float = 0.25,
    ):
        self.settings = settings
        self.cache = cache
        self.health_interval = health_interval
        self._active: ActiveRuntime | None = None
        self._lock = asyncio.Lock()
        self._control = httpx.AsyncClient(
            base_url=settings.control_plane_url.rstrip("/"),
            timeout=httpx.Timeout(30.0, connect=5.0),
            transport=control_transport,
        )
        self._proxy = httpx.AsyncClient(
            timeout=httpx.Timeout(None, connect=5.0),
            follow_redirects=False,
        )
        self._log_dir = settings.cache_dir / ".logs"
        self._log_dir.mkdir(parents=True, exist_ok=True)

    @property
    def active(self) -> ActiveRuntime | None:
        return self._active

    async def _control_files(
        self, artifact_id: int, manifest: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        try:
            response = await self._control.get(
                f"/v1/artifacts/{artifact_id}/worker-download",
                headers={"X-Internal-Token": self.settings.internal_token},
            )
        except httpx.HTTPError as exc:
            raise RuntimeStartError(
                f"control plane unreachable while authorizing artifact: "
                f"{type(exc).__name__}"
            ) from exc
        if response.status_code != 200:
            raise RuntimeStartError(
                f"artifact authorization failed with HTTP {response.status_code}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeStartError(
                "artifact authorization response is invalid"
            ) from exc
        if payload.get("artifact_id") != artifact_id:
            raise RuntimeStartError("artifact authorization response id mismatch")
        files = payload.get("files")
        if not isinstance(files, list):
            raise RuntimeStartError("artifact authorization response has no files")
        expected = {item["path"]: item for item in manifest}
        received: dict[str, dict[str, Any]] = {}
        for item in files:
            if not isinstance(item, dict):
                raise RuntimeStartError("artifact authorization entry is invalid")
            path = item.get("path")
            if path not in expected:
                raise RuntimeStartError("artifact authorization returned an extra file")
            if (
                item.get("size_bytes") != expected[path]["size_bytes"]
                or normalize_sha_for_compare(item.get("sha256"))
                != expected[path]["sha256"]
            ):
                raise RuntimeStartError(
                    f"artifact authorization mismatch for file {path}"
                )
            received[path] = item
        if set(received) != set(expected):
            raise RuntimeStartError("artifact authorization is missing files")
        return files

    async def start(self, payload: Any) -> dict[str, Any]:
        request = validate_start_payload(payload)
        deployment_id = request["deployment_id"]
        async with self._lock:
            if self._active is not None:
                if self._active.process.poll() is not None:
                    await self._cleanup_active()
                elif self._active.deployment_id == deployment_id:
                    if await self._healthy(self._active.port):
                        return self._status(self._active)
                    raise RuntimeConflictError(
                        "same deployment is already starting on this worker"
                    )
                else:
                    raise RuntimeConflictError(
                        f"worker is already serving deployment "
                        f"{self._active.deployment_id}"
                    )

            files = await self._control_files(
                request["artifact_id"], request["artifact_manifest"]
            )
            lease_id = f"deployment-{deployment_id}"
            try:
                root = await self.cache.acquire(
                    artifact_id=request["artifact_id"],
                    manifest=request["artifact_manifest"],
                    files=files,
                    lease_id=lease_id,
                )
            except CacheError as exc:
                raise RuntimeStartError(str(exc)) from exc

            try:
                model_path = self._model_path(request, root)
                binary = self._resolve_binary(request["runtime"])
                port = _free_local_port()
                argv = build_runtime_argv(
                    request["runtime"],
                    binary=binary,
                    model_path=model_path,
                    port=port,
                    model_name=request["model_name"],
                    config=request["runtime_config"],
                )
                active = await self._launch(request, argv, port, model_path, lease_id)
            except Exception:
                self.cache.release(lease_id)
                await self.cache.evict_unleased()
                raise
            self._active = active
            return self._status(active)

    def _model_path(self, request: dict[str, Any], root: Path) -> Path:
        if request["runtime"] == "llama_cpp_managed":
            return root / request["artifact_manifest"][0]["path"]
        return root

    def _resolve_binary(self, runtime: str) -> str:
        configured = (
            self.settings.llama_cpp_bin
            if runtime == "llama_cpp_managed"
            else self.settings.vllm_bin
        )
        if os.path.sep in configured:
            if not os.path.isfile(configured) or not os.access(configured, os.X_OK):
                raise RuntimeStartError(
                    f"runtime binary is not executable: {configured}"
                )
            return configured
        resolved = shutil.which(configured)
        if resolved is None:
            raise RuntimeStartError(f"runtime binary not found: {configured}")
        return resolved

    async def _launch(
        self,
        request: dict[str, Any],
        argv: list[str],
        port: int,
        model_path: Path,
        lease_id: str,
    ) -> ActiveRuntime:
        deployment_id = request["deployment_id"]
        self._log_dir.mkdir(parents=True, exist_ok=True)
        log_path = self._log_dir / f"deployment-{deployment_id}.log"
        try:
            process = await asyncio.to_thread(_spawn, argv, log_path)
        except OSError as exc:
            raise RuntimeStartError(f"failed to launch runtime: {exc}") from exc
        upstream_model = (
            request["runtime_config"].get("upstream_model") or request["model_name"]
        )
        active = ActiveRuntime(
            deployment_id=deployment_id,
            artifact_id=request["artifact_id"],
            runtime=request["runtime"],
            process=process,
            port=port,
            upstream_model=str(upstream_model),
            log_path=log_path,
        )
        started = time.monotonic()
        while time.monotonic() - started < self.settings.start_timeout_seconds:
            if process.poll() is not None:
                await self._terminate(active)
                self.cache.release(lease_id)
                raise RuntimeStartError(
                    f"runtime exited with status {process.returncode}: "
                    f"{self._log_tail(log_path)}"
                )
            if await self._healthy(port):
                return active
            await asyncio.sleep(self.health_interval)
        await self._terminate(active)
        self.cache.release(lease_id)
        raise RuntimeStartError(
            f"runtime did not become healthy within "
            f"{self.settings.start_timeout_seconds}s: {self._log_tail(log_path)}"
        )

    async def _healthy(self, port: int) -> bool:
        try:
            response = await self._proxy.get(
                f"http://127.0.0.1:{port}/health",
                timeout=httpx.Timeout(2.0, connect=1.0),
            )
        except httpx.HTTPError:
            return False
        return response.status_code == 200

    def _log_tail(self, path: Path, limit: int = 500) -> str:
        try:
            with path.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - limit))
                return handle.read().decode("utf-8", "replace").strip()
        except OSError:
            return ""

    def _status(self, active: ActiveRuntime) -> dict[str, Any]:
        return {
            "status": "ready",
            "deployment_id": active.deployment_id,
            "artifact_id": active.artifact_id,
            "runtime": active.runtime,
            "upstream_model": active.upstream_model,
            "pid": active.process.pid,
        }

    async def health(self) -> tuple[bool, dict[str, Any]]:
        async with self._lock:
            active = self._active
            if active is None:
                return False, {"status": "idle", "detail": "no active deployment"}
            if active.process.poll() is not None:
                await self._cleanup_active()
                return False, {
                    "status": "failed",
                    "detail": "managed runtime process exited",
                }
            healthy = await self._healthy(active.port)
            if not healthy:
                return False, {
                    "status": "starting",
                    "detail": "managed runtime is not ready",
                    "deployment_id": active.deployment_id,
                }
            return True, self._status(active)

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            if self._active is None:
                return {"status": "stopped"}
            deployment_id = self._active.deployment_id
            await self._cleanup_active()
            return {"status": "stopped", "deployment_id": deployment_id}

    async def _cleanup_active(self) -> None:
        active = self._active
        if active is None:
            return
        self._active = None
        await self._terminate(active)
        self.cache.release(f"deployment-{active.deployment_id}")
        await self.cache.evict_unleased()

    async def _terminate(self, active: ActiveRuntime) -> None:
        process = active.process
        if process.poll() is None:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                await asyncio.to_thread(
                    process.wait, timeout=self.settings.stop_timeout_seconds
                )
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                try:
                    await asyncio.to_thread(process.wait, timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    async def proxy(self, request, path: str, query: str) -> httpx.Response | Any:
        active = self._active
        if active is None or active.process.poll() is not None:
            raise RuntimeManagerError("no active managed runtime", 503)
        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower()
            not in {
                "host",
                "connection",
                "content-length",
                "transfer-encoding",
                "accept-encoding",
                "x-internal-token",
            }
        }
        body = await request.body()
        url = f"http://127.0.0.1:{active.port}{path}"
        if query:
            url = f"{url}?{query}"
        upstream_request = self._proxy.build_request(
            request.method, url, headers=headers, content=body
        )
        try:
            return await self._proxy.send(upstream_request, stream=True)
        except httpx.HTTPError as exc:
            raise RuntimeManagerError(
                f"managed runtime unavailable: {type(exc).__name__}", 503
            ) from exc

    async def aclose(self) -> None:
        async with self._lock:
            await self._cleanup_active()
        await self._control.aclose()
        await self._proxy.aclose()


def _spawn(argv: list[str], log_path: Path) -> subprocess.Popen:
    with log_path.open("wb") as log:
        return subprocess.Popen(
            argv,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )


def normalize_sha_for_compare(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.lower().removeprefix("sha256:")
