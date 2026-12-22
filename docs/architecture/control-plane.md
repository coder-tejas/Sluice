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
- The router still serves a static model (D51); registry/deployment-driven
  routing is M10.
