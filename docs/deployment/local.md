# Local deployment

Run infrastructure dependencies only (PostgreSQL, Redis, SeaweedFS S3,
Prometheus, Grafana) for local development:

```bash
make docker-up
```

Artifact storage is provided by SeaweedFS through the S3 API (MinIO's
open-source server is archived and no longer distributable). The bucket is
auto-created for local development.

Full demo stack (API, router, llama.cpp, Prometheus, Grafana):

```bash
docker compose up -d --build postgres seaweedfs api llama-server router
export SLUICE_DATABASE_URL=postgresql://Sluice:Sluice@localhost:5432/Sluice
(cd apps/api && ../../.venv/bin/python -m alembic upgrade head)
.venv/bin/python scripts/deployment/bootstrap_demo.py \
    --worker-endpoint http://llama-server:8080
```

`bootstrap_demo.py` registers the demo model and version, creates the
deployment, starts it, and prints a new API key. The router picks the
deployment up from the routing snapshot within one refresh interval; no router
restart is needed. Add more workers by passing `--worker-endpoint` again (for
example a second llama.cpp container on the Compose network) and the router
load-balances across them. Stop or delete a deployment in the control plane and
the route disappears after the next refresh.

Production parity comes from Terraform + Helm, not Compose.
