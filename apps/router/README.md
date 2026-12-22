# sluice-router

OpenAI-compatible gateway for Sluice. It serves `/v1/models`,
`/v1/chat/completions` (including SSE streaming), and `/v1/embeddings` by
routing to ready deployments from the control-plane routing snapshot. It has no
database dependency and no static worker configuration.

All `/v1` endpoints require `Authorization: Bearer sk-sluice-...`; keys are
created in the control plane (`POST /v1/api-keys`).

## Routing

The router polls `GET /v1/routing/snapshot` with `X-Internal-Token` in the
background and replaces an immutable in-memory snapshot atomically.

- A bare model id selects the highest ready version; `model@version` pins a
  version. `/v1/models` advertises both forms.
- Deployments declare `runtime_config.capabilities` (`chat`, `embeddings`, or
  both). Chat and embedding requests only select workers that support that
  operation; deployments without the key are chat-only.
- Workers for the selected version are chosen round-robin with in-flight lease
  accounting, including for the full lifetime of a streaming response.
- Timeout, transport failure, and upstream 502/503/504 fail over to another
  worker up to `SLUICE_ROUTING_MAX_ATTEMPTS`, but only before the response is
  committed. 4xx responses and started streams are never retried.
- A failed worker cools down for `SLUICE_ROUTING_COOLDOWN` seconds.
- A failed snapshot refresh keeps the last-known-good snapshot until
  `SLUICE_ROUTING_MAX_AGE`; after that inference fails closed with 503.
  An authoritative empty snapshot removes routes immediately.
- When a deployment configures `upstream_model`, the router sends that alias
  upstream and rewrites the response model back to the requested public id.

`/v1/embeddings` accepts an OpenAI input string or array (at most 2048 items)
and rejects streaming with 400. Embedding usage records prompt tokens and a
zero completion count, since llama.cpp reports prompt/total only.

Unknown models return 404 `model_not_found`; unavailable models, no eligible
worker, and stale routing return 503.

## Accounting and streaming

Each logical request produces one usage event queued in memory and delivered
asynchronously to the control plane, attributed to the deployment and model
version of the final response. When the client did not request streaming usage,
the router asks llama.cpp for `stream_options.include_usage` internally and
hides the usage-only SSE event, so the client contract is unchanged. Delivery
is at-most-once with bounded retries; drops are logged.

`GET /metrics` exposes HTTP, inference, upstream, routing, and accounting
metrics in Prometheus format. It is internal, unauthenticated, and must not be
publicly exposed.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `SLUICE_UPSTREAM_TIMEOUT` | `300` | upstream read timeout (seconds) |
| `SLUICE_CONTROL_PLANE_URL` | `http://api:8000` | control plane for key verification and routing snapshots |
| `SLUICE_AUTH_CACHE_TTL` | `30` | seconds a key verification result is cached |
| `SLUICE_AUTH_TIMEOUT` | `2` | auth request timeout (seconds) |
| `SLUICE_INTERNAL_TOKEN` | empty | shared secret for snapshots and usage ingestion; empty disables both |
| `SLUICE_ROUTING_REFRESH_INTERVAL` | `10` | snapshot refresh interval (seconds) |
| `SLUICE_ROUTING_REFRESH_TIMEOUT` | `3` | snapshot fetch timeout (seconds) |
| `SLUICE_ROUTING_MAX_AGE` | `60` | maximum usable snapshot age before fail-closed |
| `SLUICE_ROUTING_COOLDOWN` | `5` | worker cooldown after a failed attempt (seconds) |
| `SLUICE_ROUTING_MAX_ATTEMPTS` | `2` | upstream attempts per logical request |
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

Create a key, register a deployment through the control plane, and call the
gateway:

```bash
.venv/bin/python scripts/deployment/bootstrap_demo.py \
  --worker-endpoint http://llama-server:8080
KEY=$(curl -s -X POST localhost:8000/v1/api-keys \
  -H 'Content-Type: application/json' -d '{"name":"demo2"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')

curl -s localhost:8001/v1/models -H "Authorization: Bearer $KEY"
```
