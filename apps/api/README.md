# Sluice API

Control-plane REST API. Owns PostgreSQL, the model registry, and API keys. The
router is a separate process; it only calls this service for key verification.

Status: implemented for the P0 slices shipped so far — health, metadata, API
keys, model registry, deployment lifecycle, usage ledger, metrics, and the
internal routing snapshot.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/health` | Liveness |
| GET | `/v1/health/ready` | Readiness (checks PostgreSQL) |
| POST/GET/DELETE | `/v1/metadata[/{key}]` | Internal metadata CRUD proof |
| POST | `/v1/api-keys` | Create a key; raw key returned once |
| GET | `/v1/api-keys` | List keys (metadata only) |
| DELETE | `/v1/api-keys/{id}` | Soft-revoke a key |
| POST | `/v1/auth/verify` | Internal key verification for the router |
| POST/GET | `/v1/models` | Register / list models (task, metadata) |
| GET/PATCH/DELETE | `/v1/models/{slug}` | Read / update / delete a model |
| POST/GET | `/v1/models/{slug}/versions` | Register / list versions |
| GET/DELETE | `/v1/models/{slug}/versions/{version}` | Read / delete a version |
| POST/GET | `/v1/deployments` | Create / list deployments |
| GET/DELETE | `/v1/deployments/{id}` | Read / delete a deployment |
| GET | `/v1/deployments/{id}/status` | State plus a live worker health probe |
| POST | `/v1/deployments/{id}/start` | Attach a healthy llama.cpp worker |
| POST | `/v1/deployments/{id}/stop` | Detach from the worker |
| POST | `/v1/usage/events` | Internal, token-protected usage ingestion |
| GET | `/v1/usage/records` | Paginated usage ledger |
| GET | `/v1/usage/summary` | Aggregated counts and token totals |
| GET | `/v1/routing/snapshot` | Internal routing snapshot for the data plane |
| GET | `/v1/runtimes` | Runtime capability catalogue |
| POST | `/v1/artifacts/uploads` | Create a scoped upload session |
| POST | `/v1/artifacts/uploads/{id}/complete` | Complete and verify upload (idempotent) |
| DELETE | `/v1/artifacts/uploads/{id}` | Abort an upload |
| GET | `/v1/artifacts` | List artifacts with filters/pagination |
| GET | `/v1/artifacts/{id}` | Artifact metadata |
| GET | `/v1/artifacts/{id}/download` | Short-lived download URLs |
| DELETE | `/v1/artifacts/{id}` | Delete an unreferenced artifact |
| GET | `/metrics` | Prometheus exposition (internal) |

Registry rules: `model_type` is one of the supported categories (`llm`, `slm`,
`embedding`, `reranking`, `vision`, `traditional_ml`, `custom`, ...); `task`
defaults from `model_type` and is extensible; version `artifact_format`
defaults from the artifact URI; optional checksums normalize to
`sha256:<hex>`; `artifact_uri` is required; versions are immutable
(D163–D168 in `decisions.md`).

Deployment rules: `runtime` must be an available adapter; `worker_endpoint` must
be an absolute http(s) URL; `runtime_config.capabilities` may list `chat`
and/or `embeddings` (default `chat`); the runtime must support the model task,
artifact format, and declared protocols, otherwise creation returns 422; READY
requires a healthy `/health` probe;
deleting a model or version with deployments is blocked (409); the worker
process is managed outside Sluice (D104–D113, D157 in `decisions.md`).

Artifact uploads use direct presigned PUT/multipart URLs; bytes never pass
through FastAPI. Managed versions reference `artifact_id` and become deployable
only after SHA-256/size verification. See `docs/architecture/artifacts.md` and
ADR-0009.

`GET /metrics` exposes control-plane, ingestion, deployment, and artifact
metrics
(see `docs/operations/metrics.md`). It is an internal endpoint and should not
be publicly exposed.

Routing snapshot: `GET /v1/routing/snapshot` requires `X-Internal-Token` and
returns every registered model/version plus only READY, supported deployments
with validated worker endpoints and declared capabilities. It is the router's only routing authority
(M10, ADR-0005); the router never queries PostgreSQL.

Usage accounting: the router posts one event per inference request to
`POST /v1/usage/events` with `X-Internal-Token` matching
`SLUICE_INTERNAL_TOKEN` (503 when unset). Ingestion is idempotent by
`request_id`; conflicting retries return 409. Token counts are NULL when the
runtime gave no authoritative usage (D114–D125 in `decisions.md`).

## Run locally

From the repository root:

```bash
uv sync --all-packages --all-extras
docker compose up -d postgres
export SLUICE_DATABASE_URL=postgresql://Sluice:Sluice@localhost:5432/Sluice
cd apps/api
../../.venv/bin/python -m alembic upgrade head
../../.venv/bin/python -m uvicorn app.main:app --port 8000
```

## Tests

The integration suite expects a reachable PostgreSQL at
`SLUICE_DATABASE_URL`; container-backed schema and migration tests manage their
own `postgres:16` container. Run from `apps/api` so the relative
`alembic.ini` resolves:

```bash
cd apps/api
../../.venv/bin/python -m pytest tests -q
```
