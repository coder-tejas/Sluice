# Control plane

Covers the Sluice control plane: API, model registry, router config,
job service, deployment controller.

Status: scaffold — design lands with implementation.

## Deployment controller (M7)

Implemented in `apps/api` as schema → repository → service → route.

- A deployment binds one immutable model version to one runtime endpoint and
  records `desired_state` (`ready`/`stopped`) separately from `observed_state`
  (`pending`, `starting`, `ready`, `stopping`, `stopped`, `failed`).
- Lifecycle transitions are serialized with row locks. `starting`/`stopping`
  are committed before the worker call; a control-plane restart fails those
  abandoned transitions at startup.
- READY requires a successful `GET {worker_endpoint}/health` from the runtime
  adapter. The P0 adapter is `llama_cpp_external`, which verifies and attaches
  to a worker Sluice does not own — it never launches or kills processes and
  exposes no Docker socket or command execution.
- A model or version referenced by any deployment cannot be deleted: the
  service returns 409 and a `RESTRICT` foreign key backs it at the database.
- The router serves only registry/deployment-driven routes (M10); there is no
  static model configuration.

## Universal model contracts (M13)

Models carry a task and extensible metadata; versions carry artifact format,
optional checksum/size, and metadata. Runtime adapters declare supported tasks,
formats, protocols, and verified hardware, and deployment creation rejects
incompatible combinations before writing a row. `GET /v1/runtimes` exposes the
catalogue. See ADR-0006/0007 and `docs/architecture/universal-contracts.md`.

## Routing snapshot (M10)

`GET /v1/routing/snapshot` is an internal-token protected view of the
registry tuned for routing: every model and version with a ready flag, and only
READY `llama_cpp_external` deployments with validated endpoints. The router
polls it; the control plane never pushes to the router and the router never
queries PostgreSQL. Eligibility, aliasing, and revision semantics are D142–D151
and ADR-0005.

## Usage ledger (M8)

`usage_records` holds one row per inference request, keyed by a unique
server-generated request id. Complete rows carry prompt/completion/total token
counts enforced by CHECK constraints; unavailable or incomplete rows carry
NULL tokens. Attribution (`api_key_id`, `model_version_id`, `deployment_id`)
uses `ON DELETE SET NULL`, so history survives deletion of those resources.

The router delivers events asynchronously over a token-protected internal
endpoint. Delivery is at-most-once: queued events are lost on a router crash,
retries are bounded, and drops are logged with counters. There is no automatic
retention yet (O11).

## Metrics (M9)

`/metrics` exposes request rate/latency/errors with normalized route templates,
explicit database-operation timing, usage-ingestion outcomes, and deployment
operations/transitions/health probes. Dashboards and development alert rules
are provisioned from `observability/`.
