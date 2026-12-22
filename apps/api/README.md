# Sluice API

Control-plane REST API. Owns PostgreSQL, the model registry, and API keys. The
router is a separate process; it only calls this service for key verification.

Status: implemented for the P0 slices shipped so far — health, metadata, API
keys, and model registry. Deployments, usage accounting, and metrics are not
built yet.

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
| POST/GET | `/v1/models` | Register / list models |
| GET/PATCH/DELETE | `/v1/models/{slug}` | Read / update / delete a model |
| POST/GET | `/v1/models/{slug}/versions` | Register / list versions |
| GET/DELETE | `/v1/models/{slug}/versions/{version}` | Read / delete a version |

Registry rules: `model_type` is `traditional_ml` or `llm`; version `runtime` is
`sklearn` or `vllm`; `artifact_uri` is required; versions are immutable; the
slug is derived from the name when omitted (D97–D103 in `decisions.md`).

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
