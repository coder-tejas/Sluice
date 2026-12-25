import hashlib
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Header, HTTPException
from sluice_worker.app import create_app
from sluice_worker.cache import ArtifactCache
from sluice_worker.config import WorkerSettings
from sluice_worker.runtime import RuntimeManager

pytestmark = pytest.mark.anyio

FAKE = Path(__file__).with_name("fake_llama_server.py")


def artifact(tmp_path):
    model = tmp_path / "uploaded.gguf"
    model.write_bytes(b"GGUF-real-bytes")
    sha = hashlib.sha256(model.read_bytes()).hexdigest()
    return model, sha


def make_settings(tmp_path):
    return WorkerSettings(
        control_plane_url="http://control",
        internal_token="worker-secret",
        cache_dir=tmp_path / "cache",
        llama_cpp_bin=str(FAKE),
        start_timeout_seconds=5,
        stop_timeout_seconds=2,
        min_free_bytes=0,
    )


def control_app(model, sha):
    app = FastAPI()

    @app.get("/v1/artifacts/{artifact_id}/worker-download")
    async def worker_download(
        artifact_id: int, x_internal_token: str = Header(default="")
    ):
        if x_internal_token != "worker-secret":
            raise HTTPException(status_code=401)
        return {
            "artifact_id": artifact_id,
            "expires_in": 900,
            "files": [
                {
                    "path": model.name,
                    "url": f"file://{model}",
                    "size_bytes": model.stat().st_size,
                    "sha256": f"sha256:{sha}",
                }
            ],
        }

    return app


def payload(model, sha, deployment_id=1, runtime="llama_cpp_managed"):
    config = {"ctx_size": 512, "threads": 1} if runtime == "llama_cpp_managed" else {}
    return {
        "deployment_id": deployment_id,
        "artifact_id": 7,
        "artifact_format": "gguf" if runtime == "llama_cpp_managed" else "safetensors",
        "artifact_manifest": [
            {"path": model.name, "size_bytes": model.stat().st_size, "sha256": sha}
        ],
        "model_name": "uploaded-model",
        "model_task": "text-generation",
        "runtime": runtime,
        "runtime_config": config,
    }


async def test_start_proxy_conflict_stop(tmp_path):
    model, sha = artifact(tmp_path)
    settings = make_settings(tmp_path)
    cache = ArtifactCache(settings.cache_dir)
    control = httpx.ASGITransport(app=control_app(model, sha))
    manager = RuntimeManager(
        settings, cache, control_transport=control, health_interval=0.05
    )
    app = create_app(settings, cache=cache, manager=manager, control_transport=control)
    async with httpx.AsyncClient(
        base_url="http://worker", transport=httpx.ASGITransport(app=app)
    ) as client:
        missing = await client.post("/internal/start", json=payload(model, sha))
        assert missing.status_code == 401
        started = await client.post(
            "/internal/start",
            json=payload(model, sha),
            headers={"x-internal-token": "worker-secret"},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "ready"

        health = await client.get("/health")
        assert health.status_code == 200

        response = await client.post(
            "/v1/chat/completions",
            json={"model": "uploaded-model", "messages": [], "stream": False},
        )
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == "hello"

        streamed = await client.post(
            "/v1/chat/completions",
            json={"model": "uploaded-model", "messages": [], "stream": True},
        )
        assert streamed.status_code == 200
        assert "text/event-stream" in streamed.headers["content-type"]
        assert "[DONE]" in streamed.text

        conflict = await client.post(
            "/internal/start",
            json=payload(model, sha, deployment_id=2),
            headers={"x-internal-token": "worker-secret"},
        )
        assert conflict.status_code == 409

        stopped = await client.post(
            "/internal/stop", headers={"x-internal-token": "worker-secret"}
        )
        assert stopped.status_code == 200
        assert (await client.get("/health")).status_code == 503
    await manager.aclose()
    await cache.aclose()


async def test_vllm_missing_binary_is_reported_not_faked(tmp_path):
    model, sha = artifact(tmp_path)
    settings = make_settings(tmp_path)
    settings.vllm_bin = "/definitely/missing/vllm"
    cache = ArtifactCache(settings.cache_dir)
    control = httpx.ASGITransport(app=control_app(model, sha))
    manager = RuntimeManager(settings, cache, control_transport=control)
    try:
        with pytest.raises(Exception) as exc:
            await manager.start(payload(model, sha, runtime="vllm"))
        assert "not found" in str(exc.value) or "executable" in str(exc.value)
    finally:
        await manager.aclose()
        await cache.aclose()


def test_vllm_start_argv_and_validation_are_allowlisted():
    from sluice_worker.runtime import (
        RuntimeManagerError,
        build_runtime_argv,
        validate_runtime_config,
    )

    argv = build_runtime_argv(
        "vllm",
        binary="/opt/vllm/bin/vllm",
        model_path=Path("/cache/model"),
        port=18000,
        model_name="demo",
        config={
            "upstream_model": "served",
            "tensor_parallel_size": 2,
            "dtype": "bfloat16",
            "max_model_len": 4096,
        },
    )
    assert argv[:3] == ["/opt/vllm/bin/vllm", "serve", "/cache/model"]
    assert "--served-model-name" in argv and "served" in argv
    assert "--trust-remote-code" not in argv
    with pytest.raises(RuntimeManagerError):
        validate_runtime_config("vllm", {"trust_remote_code": True})
    with pytest.raises(RuntimeManagerError):
        validate_runtime_config("vllm", {"tensor_parallel_size": 128})
