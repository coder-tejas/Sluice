# Data plane

The data plane serves inference. It consists of the OpenAI-compatible router
and the model workers it routes to.

## Routing

The router is database-free. It polls the control plane's internal
`GET /v1/routing/snapshot` endpoint and keeps an immutable in-memory snapshot:

```mermaid
sequenceDiagram
    participant R as Router
    participant A as Control plane
    participant W1 as llama.cpp worker 1
    participant W2 as llama.cpp worker 2
    R->>A: GET /v1/routing/snapshot (X-Internal-Token)
    A-->>R: models, versions, READY deployments
    R->>R: replace snapshot atomically
    Note over R: select version and worker round-robin
    R->>W1: POST /v1/chat/completions
    alt timeout, transport error, or 502/503/504
        R->>W2: retry alternate worker
    else success
        W1-->>R: response or SSE stream
    end
```

- A bare model id selects the highest ready version; `model@version` pins a
  version. Rate limits and per-version routing are deliberate, not accidental.
- Workers for the selected version are chosen round-robin. In-flight leases
  are held for the full request, including a streaming response.
- Failed workers enter a short cooldown and are excluded from this request's
  retries. Retries only happen before the response is committed.
- Snapshot refreshes replace routes atomically. A failed refresh keeps the
  last-known-good snapshot until its max age; after that, inference fails
  closed with 503 instead of routing on stale state. An authoritative empty
  snapshot removes all routes.

Details and configuration are in `apps/router/README.md`; the decision record
is [ADR-0005](../adr/ADR-0005-routing-snapshot.md).

## Workers

Runtimes declare capabilities (tasks, artifact formats, protocols, verified
hardware) through the runtime contract; the control plane rejects incompatible
deployments before routing them. The currently available runtime is
`llama_cpp_external`: Sluice attaches to a llama.cpp server it does not own. Deployments record the worker endpoint and capabilities
(`chat`, `embeddings`, or both); readiness requires a healthy `GET /health`
probe from the control plane. A deployment can set
`runtime_config.upstream_model` when its llama.cpp `--alias` differs from the
public model slug. The worker must be started with `--embeddings --pooling mean`
for embedding traffic.

## Embeddings

`POST /v1/embeddings` uses the same auth, snapshot, lease, retry, and accounting
path as chat, but only selects deployments whose capabilities include
`embeddings`. Input may be a string or an array of up to 2048 items; streaming
is rejected. The router rewrites the response model to the requested public id
and records prompt tokens with zero completion tokens. Real callback/runtime
verification uses the demo Qwen worker; the technical path is validated, not
embedding quality.

## Usage accounting

The router emits one usage event per logical inference request, attributed to
the deployment and model version that produced the final response. Events are
delivered asynchronously to the control plane (ADR-0003); inference never waits
for PostgreSQL. Tokens come only from the runtime's authoritative `usage`;
missing or interrupted usage is recorded as unavailable, never estimated.

## Streaming

SSE bytes are relayed incrementally. The router asks llama.cpp for
`stream_options.include_usage` internally when the client did not request it,
extracts usage without buffering the stream, and hides the usage-only event
from clients that did not ask. The upstream model alias is rewritten to the
public requested model id in both JSON and SSE responses.

## Metrics

The router exposes HTTP, inference, upstream, routing, and accounting metrics
under `/metrics`; Prometheus scrapes it alongside the API and llama.cpp. See
`docs/operations/metrics.md`.
