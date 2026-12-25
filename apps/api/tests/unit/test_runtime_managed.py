import asyncio

import httpx
import pytest

from app.runtime import LlamaCppManagedRuntime, VllmRuntime


def run(coro):
    return asyncio.run(coro)


def managed(handler):
    return LlamaCppManagedRuntime(
        timeout=1.0,
        start_timeout=5.0,
        internal_token="secret",
        transport=httpx.MockTransport(handler),
    )


def test_managed_health_sends_no_internal_token():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["token"] = request.headers.get("x-internal-token")
        return httpx.Response(200, json={"status": "ok"})

    health = run(managed(handler).check_health("http://worker:8090/"))

    assert health.healthy is True
    assert seen == {"path": "/health", "token": None}


def test_managed_health_idle_reports_detail():
    def handler(request):
        return httpx.Response(503, json={"detail": "no active deployment"})

    health = run(managed(handler).check_health("http://worker:8090"))

    assert health.healthy is False
    assert health.reason == "no active deployment"


def test_managed_start_posts_authenticated_payload():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["token"] = request.headers.get("x-internal-token")
        seen["json"] = request.read()
        return httpx.Response(200, json={"status": "ready"})

    health = run(managed(handler).start("http://worker:8090", {"deployment_id": 4}))

    assert health.healthy is True
    assert seen["path"] == "/internal/start"
    assert seen["token"] == "secret"
    assert b'"deployment_id":4' in seen["json"]


def test_managed_start_failure_surfaces_worker_detail():
    def handler(request):
        return httpx.Response(500, json={"detail": "runtime exited"})

    health = run(managed(handler).start("http://worker:8090", {}))

    assert health.healthy is False
    assert "runtime exited" in (health.reason or "")


def test_managed_stop_is_authenticated_and_idempotent_on_network_error():
    seen = {}

    def handler(request):
        seen["token"] = request.headers.get("x-internal-token")
        raise httpx.ConnectError("gone", request=request)

    assert run(managed(handler).stop("http://worker:8090")) is None
    assert seen["token"] == "secret"


def test_llama_managed_validates_unknown_and_invalid_config():
    runtime = managed(lambda request: httpx.Response(200))
    runtime.validate_config(
        {"ctx_size": 1024, "threads": 2, "parallel": 1, "upstream_model": "demo"},
        task="text-generation",
        artifact_format="gguf",
    )
    with pytest.raises(ValueError, match="unsupported"):
        runtime.validate_config(
            {"evil": True}, task="text-generation", artifact_format="gguf"
        )
    with pytest.raises(ValueError, match="ctx_size"):
        runtime.validate_config(
            {"ctx_size": 1}, task="text-generation", artifact_format="gguf"
        )
    with pytest.raises(TypeError, match="integer"):
        runtime.validate_config(
            {"threads": True}, task="text-generation", artifact_format="gguf"
        )


def test_vllm_rejects_remote_code_and_unsupported_precision():
    runtime = VllmRuntime(timeout=1.0, start_timeout=5.0, internal_token="secret")
    with pytest.raises(ValueError, match="trust_remote_code"):
        runtime.validate_config(
            {"trust_remote_code": True},
            task="text-generation",
            artifact_format="safetensors",
        )
    with pytest.raises(ValueError, match="dtype"):
        runtime.validate_config(
            {"dtype": "int8"}, task="text-generation", artifact_format="safetensors"
        )
    runtime.validate_config(
        {"dtype": "bfloat16", "tensor_parallel_size": 2, "gpu_memory_utilization": 0.9},
        task="text-generation",
        artifact_format="safetensors",
    )


def test_vllm_start_argv_is_allowlisted(monkeypatch):
    monkeypatch.setenv("SLUICE_VLLM_BIN", "/opt/vllm/bin/vllm")
    runtime = VllmRuntime(timeout=1.0)
    argv = runtime.start_argv(
        "/cache/model",
        18000,
        {
            "upstream_model": "demo",
            "max_model_len": 4096,
            "tensor_parallel_size": 2,
            "dtype": "bfloat16",
            "gpu_memory_utilization": 0.8,
        },
    )
    assert argv[0] == "/opt/vllm/bin/vllm"
    assert argv[:3] == ["/opt/vllm/bin/vllm", "serve", "/cache/model"]
    assert "--served-model-name" in argv and "demo" in argv
    assert "--trust-remote-code" not in argv
    assert "--quantization" not in argv
