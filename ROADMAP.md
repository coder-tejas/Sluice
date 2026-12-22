# Sluice — Roadmap

Milestones are vertical slices, ordered by the demo-critical path (decision
D2). A milestone is **done** only when it is implemented, tested, and verified
against the honest-scope rule (D4). Design detail lives in `decisions.md` and
`docs/adr/`; this file only tracks order and state.

Status values: **Done**, **In progress**, **Next**, **Planned**, **Deferred**.

## P0 — resume-project target

| # | Milestone | Scope | Status |
|---|---|---|---|
| M1 | Workspace foundation | uv/pnpm workspace, configs, docs skeleton | Done |
| M2 | API foundation | settings, sync + async DB, sessions, errors, request IDs, logging, `system_metadata` | Done |
| M3 | Metadata CRUD slice | schema → repository → service → route proof, Alembic | Done |
| M4 | Registry schema | `models`, `model_versions` tables, ADR-0002, constraints | Done |
| M4a | Data plane | router, `GET /v1/models`, chat completions (stream + non-stream), OpenAI errors, llama.cpp compose stack | Done |
| M5 | API keys + router auth | hashed keys, create/list/revoke, `/v1/auth/verify`, router bearer enforcement + TTL cache | Done |
| M6 | Registry CRUD | model + version create/read/list/update/delete with validation | Done |
| M7 | Deployments | deployment records, state machine, start/stop/delete/status, worker health, O4 integrity | Done |
| M8 | Token accounting | per-request usage ledger, streaming + non-streaming capture, usage API | Done |
| M9 | Core metrics | Prometheus `/metrics`, inference/accounting/deployment metrics, dashboards, alerts | Done |
| M10 | Registry-driven routing | router selects worker from registry/deployment state (O5) | Done |
| M11 | CI enforcement | lint + pytest (Testcontainers) in GitHub Actions (D86) | Done |

## P1 — after P0

| # | Milestone | Scope | Status |
|---|---|---|---|
| M12 | Embeddings API | `/v1/embeddings`, capability-aware deployments, usage/metrics | Done |
| — | Legacy completions | `/v1/completions` (stream + non-stream) | Planned |
| — | Sampling params | OpenAI parameter parity and validation | Planned |
| — | Tool calling and JSON mode | Structured outputs on chat | Planned |
| — | Backpressure and queues | Bounded admission, 429/503 policy | Planned |
| — | MinIO artifacts | Upload and artifact-backed versions | Planned |
| — | Benchmark harness | Repeatable throughput/latency runs | Planned |
| — | Operator dashboard | Registry/deployment/routing operations view | Planned |

## P2 — later

`n`, logprobs, cancellation endpoint, vision, canary, caching, OpenTelemetry,
CLI, Kubernetes manifests, Terraform modules, eval harness.

## Known cleanup (non-blocking)

- README/Makefile/API README staleness (D90).
- Legacy `modelforge` path naming (D87).
- `apps/inference-worker` remains an intentional scaffold (D8).
