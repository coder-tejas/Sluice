# ADR-0008: Control-plane, data-plane, and provider boundaries

## Context

Sluice is expanding from local llama.cpp workers toward multiple runtimes,
hardware profiles, and clouds. Coupling inference semantics to a provider or a
runtime would make later providers invasive rewrites.

## Decision

1. **Control plane** owns durable registry/deployment/job state and
   reconciliation. It may call provider APIs but never serves inference.
2. **Data plane** (router and runtimes) serves traffic without synchronous
   database access. Routing state arrives through a snapshot.
3. **Providers** implement compute/storage/network lifecycle behind a contract.
   They do not define the inference API or model schema.
4. **Artifacts** are addressed by URI/metadata and validated before deployment.
5. Long-running provisioning/training operations use durable operation records
   and never hold database transactions open across remote waits.

## Consequences

- Runtime and provider additions are additive.
- The inference hot path remains database-free.
- Cloud provisioning can fail without corrupting desired state; reconciliation
  owns convergence.
- Cross-cloud scheduling needs a separate hardware/resource model (M20/M24).
