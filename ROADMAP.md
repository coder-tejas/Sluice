# Sluice — Roadmap

**Any model. Any runtime. Anywhere.**

Milestones are vertical slices ordered by dependency, not feature count. A
milestone is **done** only when implemented, tested, and verified against the
honest-scope rule (D4). Design detail lives in `decisions.md`, `VISION.md`, and
`docs/adr/`; this file tracks order and state.

Status values: **Done**, **In progress**, **Next**, **Planned**, **Blocked**,
**Deferred**. The directive-to-milestone bridge is
`docs/completion-tracker.md`.

## P0 — resume-project foundation

| # | Milestone | Scope | Status |
|---|---|---|---|
| M1 | Workspace foundation | uv/pnpm workspace, configs, docs skeleton | Done |
| M2 | API foundation | settings, DB sessions, errors, request ids, logging | Done |
| M3 | Metadata CRUD slice | schema → repository → service → route, Alembic | Done |
| M4 | Registry schema | model/version tables, ADR-0002, constraints | Done |
| M4a | Data plane | router, models, chat completions, llama.cpp stack | Done |
| M5 | API keys + router auth | hashed keys, verification, TTL cache | Done |
| M6 | Registry CRUD | model/version lifecycle and validation | Done |
| M7 | Deployments | state machine, worker health, integrity | Done |
| M8 | Token accounting | usage ledger, streaming capture, usage API | Done |
| M9 | Core metrics | Prometheus, Grafana, alerts | Done |
| M10 | Registry-driven routing | snapshot routing, failover, cooldown | Done |
| M11 | CI enforcement | lint + Testcontainers pytest in GitHub Actions | Done |
| M12 | Embeddings API | `/v1/embeddings`, deployment capabilities | Done |

## P1 — universal model and runtime foundation

| # | Milestone | Scope | Status |
|---|---|---|---|
| M13 | Universal model contracts | tasks, artifact metadata, runtime capability catalogue, compatibility checks | Done |
| M14 | Artifact management | uploads, checksums, S3-compatible storage, signed access, quotas | Done |
| M15 | vLLM runtime | adapter, conformance tests, managed/external worker path | Done (llama.cpp live; vLLM contract verified, GPU live run blocked) |
| M16 | ONNX Runtime | adapter for ONNX artifacts and generic prediction | Next |
| M17 | Scikit-learn / traditional ML | artifact validation and prediction protocol | Planned |
| M18 | Custom container runtime | bring-your-own-image contract and isolation baseline | Planned |
| M19 | Generalized inference protocols | completions, reranking, classification, generic `/v1/predict`; folds in legacy completions | Planned |

## P2 — infrastructure and orchestration

| # | Milestone | Scope | Status |
|---|---|---|---|
| M20 | Cloud provider contract | regions, instance types, credentials, lifecycle, cost interface | Planned |
| M21 | AWS provisioning foundation | IAM, VPC, EC2, ECR, S3, Terraform/OpenTofu; approval-gated | Planned |
| M22 | Managed EC2 deployment lifecycle | provision → register → health → drain → terminate | Planned |
| M23 | Kubernetes and Helm | manifests/chart, GPU device plugins, local kind verification | Planned |
| M24 | GPU-aware scheduling | resource matching, placement, multi-GPU constraints | Planned |
| M25 | Backpressure and limits | concurrency, bounded queues, deadlines, 429/503 policy | Planned |
| M26 | Autoscaling and reconciliation | durable operations, replicas, draining, recovery | Planned |

## P3 — optimization and benchmarking

| # | Milestone | Scope | Status |
|---|---|---|---|
| M27 | Reproducible benchmarking | config capture, raw results, latency/throughput/cost | Planned |
| M28 | Optimization job framework | durable jobs, artifact transformations, provenance | Planned |
| M29 | Quantization and conversion | GGUF/ONNX/quantization via established libraries | Planned |
| M30 | Runtime/hardware recommendation | evidence-driven compatible combinations | Planned |
| M31 | Additional optimized runtimes | SGLang, TensorRT-LLM, specialized runtimes after validation | Planned |

## P4 — training and platform

| # | Milestone | Scope | Status |
|---|---|---|---|
| M32 | Dataset registry | metadata, provenance, privacy boundaries | Planned |
| M33 | Training job orchestration | submission, status, cancellation, checkpoints | Planned |
| M34 | Traditional ML and PyTorch training | isolated training workers | Planned |
| M35 | LoRA / QLoRA fine-tuning | adapter artifacts as new versions | Planned |
| M36 | Distributed training integration | Ray/FSDP/DeepSpeed after single-node proof | Planned |
| M37 | Generalized resource accounting | compute/storage/network alongside token usage | Planned |
| M38 | Cost estimation and budgets | estimates vs provider-confirmed charges | Planned |
| M39 | Tenant isolation and authorization | projects, quotas, audit, scoped credentials | Planned |
| M40 | Management dashboard | real registry/deployment/runtime operations only | Done (operator-only; no RBAC) |
| M41 | CLI and SDK | stable API wrappers after API stabilization | Planned |
| M42 | GCP provider | provider contract conformance | Planned |
| M43 | Additional providers | Azure, RunPod, Lambda, Vast, private clusters | Planned |
| M44 | Production readiness | SLOs, runbooks, disaster recovery, security review | Planned |

## Cross-cutting rules

Security, testing, documentation, observability, and resource cleanup are
milestone acceptance criteria, not a final phase. Every milestone must record
what is Implemented, Verified, Experimental, Blocked, or Planned.

## Known cleanup (non-blocking)

- README/Makefile/API README staleness (D90).
- Legacy `modelforge` path naming (D87).
