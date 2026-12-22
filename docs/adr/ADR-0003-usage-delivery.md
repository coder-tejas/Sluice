# ADR-0003: Asynchronous usage delivery from router to control plane

## Context

Token usage must be captured per inference request with low overhead. The
router is a database-free data plane (D6, D60) and the inference path must not
block on PostgreSQL. Usage events must survive transient control-plane
outages without unbounded memory growth or added major dependencies.

## Decision

- The router emits one usage event per request and places it in a bounded
  in-memory queue drained by a single background worker.
- Delivery is an internal HTTP POST to `POST /v1/usage/events`, authenticated
  with a shared `SLUICE_INTERNAL_TOKEN`, with bounded retries and backoff.
- The control plane stores events idempotently using the router-generated
  unique `request_id`; conflicting duplicates are rejected rather than
  overwriting authoritative data.
- Delivery is at-most-once. Queue overflow and exhausted retries are logged
  and counted. A router crash loses queued events; this is documented and not
  hidden.

## Consequences

- Inference latency is unaffected by database availability and no new broker
  or worker framework is introduced.
- Brief control-plane outages can drop usage events instead of duplicating or
  blocking them.
- If exactly-once accounting becomes a requirement, a durable spool or broker
  (e.g. Redis/SQS) would replace the in-memory queue.
