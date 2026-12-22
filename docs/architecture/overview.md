# Architecture overview

Sluice is a unified AI infrastructure platform: a control plane for models,
artifacts, deployments, jobs, usage, and cost management over a data plane of
runtimes and inference workers, with provider interfaces for local and cloud
compute.

Status: foundation implemented through M14; additional runtimes and cloud
providers are planned.

## Layers

```mermaid
flowchart TB
    Client[Client / SDK / Dashboard] --> Router[Inference router]
    Router --> Runtime1[llama.cpp worker]
    Router -. future .-> Runtime2[vLLM / ONNX / custom worker]
    Control[Control plane API] --> DB[(PostgreSQL)]
    Control --> Artifacts[Artifact store]
    Control --> Providers[Provider interfaces]
    Router -->|routing snapshot| Control
    Providers -. future .-> Runtime2
```

- **Control plane** owns the registry, artifacts metadata, deployments, keys,
  jobs, accounting, and reconciliation. It never serves inference.
- **Router** is database-free. It refreshes an immutable routing snapshot and
  selects compatible deployments by operation.
- **Runtime adapters** declare capabilities and implement lifecycle/protocol
  behavior they actually support.
- **Providers** provision compute, storage, and networking behind a separate
  contract; they do not define model or inference semantics.
- **Artifacts** are untrusted external objects with immutable metadata,
  presigned access, manifests, and verified checksums.

## Current boundaries

| Concern | Implemented | Planned |
|---|---|---|
| Model contract | task, artifact format/checksum/size, metadata | richer semantic validation |
| Artifacts | uploads, SHA-256 verification, bundles, quotas, S3-compatible storage | deduplication, live AWS validation |
| Runtime | external llama.cpp (chat, embeddings, GGUF, CPU) | vLLM, ONNX, sklearn, custom containers |
| Routing | snapshot, round-robin, cooldown, failover, capability filtering | queues/backpressure, autoscaling |
| Providers | local Docker/Compose | AWS, Kubernetes, GCP, others |
| Jobs | none | optimization, benchmarking, training |
| Tenancy | single local operator | projects, quotas, audit |

See `VISION.md`, `ROADMAP.md`, ADR-0006/0007/0008/0009, and the data-plane,
runtime-matrix, provider-matrix, and threat-model documents.
