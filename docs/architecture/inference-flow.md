# Inference flow

Covers the request lifecycle: gateway → auth → router → worker → model,
plus async jobs (SQS), retries, fallback, tracing, and usage accounting.

## Routing (M10)

1. The router verifies the bearer key through the control plane (cached).
2. It resolves the requested operation (`chat` or `embeddings`) and model
   against its current routing snapshot. Deployments without the requested
   capability are not candidates:
   unknown model → 404, no ready version or worker → 503, stale snapshot → 503.
3. It leases a worker for the selected version (round-robin, in-flight count)
   and forwards the request with the deployment upstream alias when configured.
4. Timeout, transport failure, and 502/503/504 retry another worker up to the
   attempt limit, but only before the response is committed.
5. A failed worker cools down; retries exclude workers already tried.

The snapshot, eligibility rules, and staleness behavior are documented in
`docs/architecture/data-plane.md` and ADR-0005.

## Usage accounting (M8)

1. The router accepts an authenticated `/v1/chat/completions` request.
2. Non-streaming: it reads the runtime `usage` object from a 200 response.
   Streaming: it adds `stream_options.include_usage` upstream when the client
   did not ask for it, parses SSE incrementally, records the final usage event,
   and hides that event from clients that did not request it.
3. It builds one event with a server-generated request id, the verified key
   id, requested model, final deployment and model version, outcome, status,
   timestamps, and either complete or NULL token counts.
4. The event enters a bounded in-memory queue drained by a single worker that
   POSTs to the control plane. Inference never waits for PostgreSQL.
5. The control plane stores the event idempotently in `usage_records`; the
   usage API aggregates rows in PostgreSQL.

If usage is missing, malformed, or the stream is interrupted, the row records
that explicitly instead of estimating tokens.

## Metrics (M9)

The router records every request at the ASGI layer (duration through stream
completion), plus inference outcomes, TTFT at the first non-empty content
delta, authoritative token counts, per-request throughput, upstream failures,
and accounting queue/delivery state. Missing usage is counted as unavailable,
never as zero. `/metrics` is scraped by Prometheus (see
`docs/operations/metrics.md`).
