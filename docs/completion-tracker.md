# Sluice completion tracker

Persistent bridge from the product directive to repository milestones. A
capability is **Done** only when implemented, tested, and verified under the
honest-scope rule (D4). Details and evidence live in `PROGRESS.md`; ordering
lives in `ROADMAP.md`.

Last updated: 2026-12-25 (after M15 local commit `b5775e8`).

| Directive capability | Repository milestone | Status | Evidence / remaining work |
|---|---|---|---|
| Core platform foundation | M1–M12 | Done | API, registry, deployment lifecycle, router, accounting, metrics, embeddings, routing |
| Universal contracts and artifact management | M13–M14 | Done | Capability catalogue, verified uploads, S3-compatible storage, quotas |
| Operator dashboard | M14.5 / M40 | Done (operator-only) | Functional Next.js console; no auth/RBAC; planned backend surfaces are labelled |
| Uploaded artifact execution in managed workers | M15 | Done | Lease-aware cache, verified materialization, process supervision, live 469 MiB GGUF chat and SSE through router |
| vLLM runtime | M15 | Contract verified; live blocked | Control-plane and worker adapters, allowlisted argv, config validation, missing-binary behavior; needs CUDA GPU and vLLM binary for live proof |
| Universal model runtime breadth | M16–M19 | Planned | ONNX, traditional ML, custom containers, generalized inference protocols; M16 is next |
| AWS/cloud provider architecture | M20–M22 | Planned | Provider contract, Terraform/OpenTofu foundation, managed EC2 lifecycle; approval-gated, no credentials or spend authorized here |
| Kubernetes and GPU-aware scheduling | M23–M24 | Planned | Helm/manifests and resource matching; no cluster hardware verification yet |
| Backpressure, limits, reconciliation | M25–M26 | Planned | Concurrency, queues, deadlines, durable operations, autoscaling |
| Reproducible benchmarks and optimization | M27–M31 | Planned | Benchmark capture, job framework, quantization/conversion, recommendations, extra runtimes |
| Training and datasets | M32–M36 | Planned | Dataset registry, training jobs, traditional/PyTorch training, LoRA, distributed training |
| Security and tenant isolation | M39 + cross-cutting | Partial | Artifact integrity, internal-token boundaries, allowlisted configs, path/checksum protections done; tenant RBAC and audit planned |
| Resource accounting, cost, budgets | M37–M38 | Planned | Token usage exists; compute/storage/cost budgets planned |
| CLI/SDK and additional providers | M41–M44 | Planned | After API stabilization; production readiness remains open |
| AI integrations (RAG, agents, evals, tuning UI) | M32–M36 / M40 | UI contracts only | Dashboard pages document missing backend contracts; no simulated behavior |

## Active constraints

- All work is local; no remote pushes, paid cloud provisioning, or secrets.
- Verification evidence must be real; vLLM GPU and AWS behavior remain
  unverified rather than simulated.
- The next repository milestone is M16 (ONNX Runtime adapter and generic
  prediction path), followed by M17 traditional ML and M19 generalized
  inference protocols.
