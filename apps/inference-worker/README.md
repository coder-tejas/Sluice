# Sluice inference worker

Managed inference worker agent for uploaded model artifacts.

The agent is the only component that downloads and materializes model files.
It runs a lease-aware local artifact cache, verifies every file against the
control-plane manifest (size and SHA-256), supervises one managed runtime
process, and proxies OpenAI-compatible `/v1/*` requests to it.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | 200 when a managed runtime is ready; 503 when idle/starting/failed |
| POST | `/internal/start` | Authenticated; materialize an artifact and start its runtime |
| POST | `/internal/stop` | Authenticated; stop the runtime, release the cache lease, evict if needed |
| GET/POST | `/v1/{path}` | Proxied to the active runtime, including streaming responses |

`/internal/start` and `/internal/stop` require `x-internal-token` matching
`SLUICE_WORKER_INTERNAL_TOKEN`. The worker serves one active deployment at a
time; a conflicting start returns 409.

## Cache and materialization

- Cache entries are named by artifact id and manifest digest.
- Downloads go to a temporary directory, then are verified and atomically
  renamed. Interrupted temporary directories are removed on startup.
- Concurrent requests for the same artifact deduplicate through a per-key lock.
- Deployment leases protect an active model from eviction. After stop, the
  lease is released and the cache can evict least-recently-used unleased
  entries to satisfy `SLUICE_WORKER_MAX_CACHE_BYTES`.
- Paths in the manifest must be relative, normalized, free of traversal and
  symlinks; downloads use URLs authorized by the control plane.
- The control plane is asked for an internal worker download manifest; public
  browser-facing presigned URLs are never used by the worker.

## Runtime contract

The start payload includes `deployment_id`, `artifact_id`, `artifact_format`,
`artifact_manifest`, `model_name`, `model_task`, `runtime`, and
`runtime_config`. Runtime configuration keys are allowlisted and validated on
both the API and worker sides.

- `llama_cpp_managed`: single `.gguf` artifact, launches
  `SLUICE_WORKER_LLAMA_CPP_BIN` (default `/opt/llama/llama-server` in the
  standalone worker image; compose uses `/app/llama-server` from the
  llama.cpp server image). Supports chat and optional embeddings flags.
- `vllm`: `safetensors`/`hf_bundle` artifact, launches
  `SLUICE_WORKER_VLLM_BIN` (default `vllm`) with an allowlisted argument set.
  The standard CPU worker image does not install vLLM; a GPU worker image or
  attached vLLM binary is required. Missing binary and contract behavior are
  reported honestly rather than simulated.

Startup returns only after the child `/health` endpoint answers 200. Model logs
are written under the cache `.logs` directory and a bounded tail is returned on
startup failure.

## Configuration

All settings use the `SLUICE_WORKER_` prefix:

| Variable | Default | Purpose |
|---|---|---|
| `SLUICE_WORKER_CONTROL_PLANE_URL` | `http://api:8000` | Internal control-plane base URL |
| `SLUICE_WORKER_INTERNAL_TOKEN` | empty | Shared internal token; empty disables management endpoints |
| `SLUICE_WORKER_CACHE_DIR` | `/var/cache/sluice/models` | Artifact cache and logs |
| `SLUICE_WORKER_MAX_CACHE_BYTES` | unset | Optional cache size cap |
| `SLUICE_WORKER_MIN_FREE_BYTES` | 64 MiB | Disk headroom preserved before downloads |
| `SLUICE_WORKER_DOWNLOAD_TIMEOUT_SECONDS` | 600 | Artifact download timeout |
| `SLUICE_WORKER_START_TIMEOUT_SECONDS` | 600 | Model load/readiness timeout |
| `SLUICE_WORKER_STOP_TIMEOUT_SECONDS` | 15 | Graceful child shutdown timeout before SIGKILL |
| `SLUICE_WORKER_LLAMA_CPP_BIN` | `/opt/llama/llama-server` | llama.cpp server binary |
| `SLUICE_WORKER_VLLM_BIN` | `vllm` | vLLM CLI binary |
| `SLUICE_WORKER_PORT` | 8090 | Agent listen port |

## Verification

```bash
cd apps/inference-worker
../../.venv/bin/python -m pytest tests/unit -q
```

The live Compose test uploads a 469 MiB GGUF through the public artifact API,
starts a `llama_cpp_managed` deployment, and verifies non-streaming and SSE
responses through the router. vLLM live inference requires a CUDA host and has
not been run in this environment.
