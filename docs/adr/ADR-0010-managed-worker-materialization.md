# ADR-0010: Managed worker artifact materialization

## Context

M14 made verified model artifacts immutable and addressable. M15 needs those
uploaded artifacts to become runnable local inference without baking weights
into images or letting the control plane execute model code. Rules:

- the control plane never deserializes untrusted artifacts or launches model
  processes;
- browser-facing presigned URLs use a public endpoint, which is unreachable
  from an internal Docker worker;
- multiple deployments must not corrupt or evict each other's cached model
  files;
- API and worker must agree on runtime arguments and reject arbitrary config.

## Decision

A dedicated `apps/inference-worker` FastAPI agent owns materialization and
process supervision for managed runtimes.

1. The control plane exposes
   `GET /v1/artifacts/{id}/worker-download` with `InternalAuth`. The S3 store
   signs worker downloads through its private/internal endpoint while keeping
   public browser downloads on the public endpoint.
2. The deployment start payload carries only identifiers and a verified manifest.
   The worker independently validates paths, sizes, checksums, runtime name,
   and allowlisted runtime configuration before requesting signed URLs.
3. Files download into a temporary directory, are verified file-by-file, and
   are atomically renamed under an artifact-id + manifest-digest key. A marker
   records the verified manifest. Concurrent requests deduplicate through a
   per-key lock; startup removes interrupted temporary directories.
4. Deployment leases protect cache entries from eviction. Stop releases the
   lease and evicts LRU unleased entries toward configured capacity; disk
   headroom prevents filling the volume.
5. The worker supervises one active child runtime, proxies `/v1/*` including
   streaming responses, and exposes `/health` as 503 until the child is ready.
   A conflicting deployment start returns 409.
6. `llama_cpp_managed` is implemented and verified with an uploaded GGUF.
   `vllm` shares the same contract with an allowlisted vLLM CLI command and a
   configurable binary path; GPU inference remains hardware-dependent and is
   not claimed as verified without a GPU host.
7. The API metrics include runtime start attempts and duration separately from
   deployment transition and worker health metrics.

## Consequences

- Uploaded artifacts become deployable without rebuilding worker images.
- The control plane and router remain off the model execution path; the router
  still treats managed worker endpoints like any other OpenAI-compatible worker.
- One managed runtime per worker agent is the current capacity model; scaling
  requires additional worker agents/endpoints.
- The worker binary is trusted deployment infrastructure; only its arguments
  and input artifacts are operator-controlled.
- vLLM verification is contract-level until executed on a CUDA host with the
  vLLM binary installed.
