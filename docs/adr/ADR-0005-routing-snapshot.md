# ADR-0005: Routing snapshot from the control plane

## Context

M4a gave the router one statically configured worker (`SLUICE_WORKER_URL`,
`SLUICE_MODEL_ID`). M7 added deployments with independent desired and observed
state, but the router could not use them. O5 asked whether one model per router
or registry-driven routing should win.

The router must stay database-free, must not call the control plane
synchronously on the inference path, and must not route on indefinitely stale
state. It also must not expose credentials or registry internals.

## Decision

The control plane owns an internal `GET /v1/routing/snapshot` endpoint. It
returns every registered model and version (with a `ready` flag) plus every
eligible deployment: `desired_state=ready`, `observed_state=ready`, supported
runtime, and a validated absolute http(s) worker endpoint. The payload carries
numeric ids, public slugs, runtime names, endpoints, and an optional
`upstream_model` alias; nothing else.

The router polls the endpoint in the background (10 s default, 3 s timeout),
stores an immutable snapshot, and serves inference from it. It keeps the
last-known-good snapshot across failed refreshes until a 60 s max age, after
which selection fails closed with 503. An empty snapshot is authoritative and
removes routes immediately.

Selection is version-aware: a bare model id picks the highest ready version,
`model@version` pins one, and workers for that version are chosen round-robin
with in-flight leases. Failed workers enter a short cooldown; retries exclude
workers already attempted. Retries occur only before response commitment and
only for timeout, transport failure, and 502/503/504. Usage attribution comes
from the lease that produced the final response.

## Consequences

- Deployment registration, start, stop, and removal change routing without a
  router restart or database access.
- Tail latency includes up to one snapshot refresh interval. Operators can
  lower `SLUICE_ROUTING_REFRESH_INTERVAL` at the cost of more control-plane
  requests.
- A router that cannot reach the control plane keeps serving for at most
  `SLUICE_ROUTING_MAX_AGE`, then rejects inference with
  `routing_unavailable`.
- Several routers each poll independently; no shared cache or coordination is
  required in P0.
- Health is deployment state plus endpoint validation, not continuous active
  probing in the router. A worker that dies between probes is discovered by
  the first failed inference and bypassed via cooldown/failover.
