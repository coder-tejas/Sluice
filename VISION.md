# Sluice Vision

**Any model. Any runtime. Anywhere.**

_Let intelligence flow._

## What Sluice is

Sluice is a unified AI infrastructure platform for importing, optimizing,
deploying, serving, and monitoring models across execution runtimes, hardware
profiles, and cloud providers. It is not only an OpenAI proxy, a llama.cpp
wrapper, or a chatbot backend: OpenAI compatibility is one protocol surface on
top of a runtime-agnostic control plane and data plane.

## Product principles

1. **Models are decoupled from runtimes.** A model version declares a task and
   artifact; runtimes declare the tasks, formats, protocols, and hardware they
   support. Compatibility is checked, not assumed.
2. **Runtimes are decoupled from clouds.** The runtime contract describes how
   to prepare, start, probe, serve, and stop. Provider contracts describe where
   compute comes from. Neither defines the public inference API.
3. **Control plane and data plane are independent.** The control plane owns
   durable state and lifecycle reconciliation. The router serves inference
   without synchronous database calls.
4. **Artifacts are untrusted data.** Sluice records identity, format, checksum,
   size, and provenance, and never deserializes unsafe model binaries in the
   control plane.
5. **Real support, honestly labelled.** Every capability is marked
   Implemented, Verified, Experimental, Planned, or Blocked. A runtime name in a
   document is not a support claim.

## Architecture layers

| Layer | Responsibility | Current state |
|---|---|---|
| Product API | Registry, deployments, keys, usage, runtime catalogue | Implemented |
| Model contracts | Task, artifact format, metadata, compatibility | Implemented (M13) |
| Artifact management | Upload, checksum, storage, signed access | Implemented (M14); AWS live unverified |
| Runtime adapters | Capability discovery, lifecycle, inference protocol | llama.cpp verified; others planned |
| Inference router | Snapshot routing, load balancing, failover, streaming | Implemented |
| Scheduler | Hardware and provider-aware placement | Planned |
| Providers | Compute, network, storage, credentials | Local Docker implemented; cloud planned |
| Training and optimization | Durable jobs, checkpoints, benchmarks | Planned |
| Observability | Metrics, dashboards, alerts, traces | Prometheus/Grafana implemented; OTel planned |
| Security and tenancy | Isolation, quotas, audit, secret handling | Baseline documented; production tenancy planned |

## Supported today

- OpenAI-compatible chat completions, streaming, and embeddings.
- Registry with universal model categories, tasks, artifact metadata, and
  immutable versions.
- Deployment lifecycle for externally managed llama.cpp workers.
- Registry/deployment-driven routing with round-robin, cooldown, failover, and
  capability filtering.
- API keys, token accounting, Prometheus metrics, Grafana dashboards, CI.

## Explicit non-goals for the current phase

- Claiming support for a runtime or provider before a conformance test proves
  it.
- Running arbitrary uploaded code in the control plane.
- Replacing Kubernetes scheduling with a bespoke scheduler.
- Payment processing or provider-confirmed billing.

See `ROADMAP.md` for milestone state and `docs/architecture/` for the design.
