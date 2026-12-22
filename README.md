# Sluice

**Any model. Any runtime. Anywhere.**

_Let intelligence flow._

Sluice is a unified AI infrastructure platform for importing, optimizing,
deploying, serving, and monitoring models across runtimes, hardware, and
clouds. The current implementation includes the control plane, registry,
deployment lifecycle, OpenAI-compatible chat/embedding router, token
accounting, and observability; cloud provisioning and additional runtimes are
planned.

See `VISION.md` for the product contract and honest support status.

## Architecture overview

A control plane (API, registry, router, jobs, deployment controller) over a
data plane of model servers (PyTorch, LLM, embeddings), backed by PostgreSQL,
Redis, S3, and SQS on AWS EKS, with Prometheus/Grafana/OpenTelemetry
observability. Details: `docs/architecture/`.

## Technology stack

Python (FastAPI), TypeScript (Next.js), PostgreSQL/RDS, Redis/ElastiCache,
S3, SQS, Docker, Kubernetes, Helm, Terraform, Prometheus, Grafana,
OpenTelemetry, GitHub Actions.

## Repository structure

Monorepo (`pnpm` + `uv` workspaces; see `docs/adr/ADR-0001-monorepo.md`):

```text
apps/            # deployable services (api, router, workers, controller, dashboard)
packages/        # shared Python + TypeScript libraries
models/          # model dirs with template configs (no weights)
infrastructure/  # Terraform modules/envs, Kubernetes manifests, Helm chart
observability/   # Prometheus, Grafana, OpenTelemetry, alerts
tests/           # integration, e2e, load, failure (planned)
docs/            # architecture, api, deployment, operations, development, adr
scripts/         # dev / deployment / testing helpers
```

## Current status

Implemented and tested locally through M10: model registry, deployment
lifecycle (external llama.cpp workers), API keys, the OpenAI-compatible
streaming router, registry/deployment-driven routing with failover, token
accounting, chat and embedding inference, Prometheus/Grafana observability, and
CI-enforced lint plus Testcontainers tests. Infrastructure provisioning
(Terraform/Helm) is next.

## Development roadmap

1. Inference core (API, registry, one model, prediction API)
2. Model infrastructure (versions, artifacts, router, async jobs)
3. Kubernetes (manifests, Helm, autoscaling)
4. AWS (Terraform modules, EKS, managed services)
5. Production operations (metrics, tracing, cost tracking)
6. Deployment intelligence (canary, rollback, quality gates, evaluation)
7. LLM infrastructure (gateway, streaming, token accounting)

## Local development prerequisites

```text
Python 3.12+, uv, Node.js 20+, pnpm, Docker, Docker Compose
Optional: kubectl, helm, terraform
```

```bash
make setup
make docker-up
```

## License

MIT — see `LICENSE`.
