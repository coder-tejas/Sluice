# ADR-0004: Prometheus metric ownership and label policy

## Context

Sluice has two HTTP services plus an inference runtime. Metrics must stay
low-overhead, testable, and safe to expose: user-controlled values (model
names, ids, URLs, keys) would create unbounded series and leak information.

## Decision

- Each service owns its metrics and exposes `/metrics` in Prometheus text
  format. The router creates a registry per application instance; the API uses
  a single process-wide registry.
- Metric names are prefixed by service or domain (`sluice_router_`,
  `sluice_inference_`, `sluice_accounting_`, `sluice_api_`, `sluice_usage_`,
  `sluice_deployment_`) so ownership is explicit.
- Labels are closed sets: HTTP method, matched route template, status code,
  streaming flag, outcome, bounded reason, runtime name, and deployment state.
  No request id, key id, deployment id, endpoint, model name, URL path, or
  exception text is ever a label.
- Router HTTP metrics and streaming duration are measured at the ASGI layer so
  auth failures, 404s, and full stream lifetimes are included without touching
  the response body.
- Inference metrics use only authoritative runtime usage. Missing usage is
  counted separately rather than mapped to zero. TTFT starts at the first
  non-empty content delta. Per-request throughput uses completion tokens over
  generation time; no estimated token counts are introduced.
- Database timing is instrumented only for explicit operations (readiness
  check, usage ingestion), not through a global SQLAlchemy hook.
- No deployment-count gauge is exposed because it cannot stay accurate across
  restarts and concurrent transitions.

## Consequences

- Series cardinality is bounded by code-level vocabularies and was ~160
  (router) and ~90 (API) in the local stack.
- Operators get latency, TTFT, token throughput, accounting health, and
  deployment health without sensitive data or per-entity labels.
- Adding a label requires a deliberate change here; adding a new runtime or
  state requires updating the closed vocabulary.
