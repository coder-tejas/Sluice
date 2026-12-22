# sluice-router

OpenAI-compatible gateway for Sluice. Proxies `/v1/models` and
`/v1/chat/completions` (including SSE streaming) to a `llama-server` worker.
All `/v1` endpoints require `Authorization: Bearer sk-sluice-...`; keys are
created in the control plane (`POST /v1/api-keys`).

Each inference request produces one usage event queued in memory and delivered
asynchronously to the control plane. When the client did not request streaming
usage, the router asks llama.cpp for `stream_options.include_usage` internally
and hides the usage-only SSE event, so the client contract is unchanged.
Delivery is at-most-once with bounded retries; drops are logged.

`GET /metrics` exposes HTTP, inference (including streaming TTFT and token
throughput), upstream, and accounting-delivery metrics in Prometheus format.
It is internal, unauthenticated, and must not be publicly exposed.

Configuration:

| Variable | Default | Purpose |
|---|---|---|
| `SLUICE_WORKER_URL` | `http://llama-server:8080` | llama.cpp server base URL |
| `SLUICE_MODEL_ID` | `qwen2.5-0.5b-instruct` | public model id |
| `SLUICE_UPSTREAM_TIMEOUT` | `300` | upstream read timeout (seconds) |
| `SLUICE_CONTROL_PLANE_URL` | `http://api:8000` | control plane used for key verification |
| `SLUICE_AUTH_CACHE_TTL` | `30` | seconds a key verification result is cached |
| `SLUICE_AUTH_TIMEOUT` | `2` | control-plane request timeout (seconds) |
| `SLUICE_INTERNAL_TOKEN` | empty | shared secret for usage ingestion; empty disables delivery |
| `SLUICE_ACCOUNTING_QUEUE_SIZE` | `1000` | bounded in-memory usage queue |
| `SLUICE_ACCOUNTING_MAX_ATTEMPTS` | `3` | delivery attempts per event |
| `SLUICE_ACCOUNTING_SHUTDOWN_TIMEOUT` | `5` | seconds to drain the queue on shutdown |

Run locally (from the repo root, so the workspace venv is synced fully):

```bash
uv sync --all-packages --all-extras
cd apps/router
uv run uvicorn sluice_router.main:app --port 8001
uv run pytest -q
```

Create a key and call the gateway:

```bash
KEY=$(curl -s -X POST localhost:8000/v1/api-keys \
  -H 'Content-Type: application/json' -d '{"name":"demo"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')

curl -s localhost:8001/v1/models -H "Authorization: Bearer $KEY"
```
