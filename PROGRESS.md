# Sluice — Progress

Session log of verified state. Update before ending any implementation
session; never mark work done without a passing test run or live check.

Last updated: 2026-12-22

---

## Checkpoint: M7 complete (2026-12-22)

### Verified

| Suite | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 113 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 11 passed |
| Migrations | `alembic upgrade head`, `alembic downgrade base`, re-upgrade (Testcontainers) | pass |
| Schema drift | `alembic check` | no new operations |
| Live worker | real `llama-server` container on `:8080`; deployment start → READY, health probe 200 | pass |
| Worker failure | stop `llama-server`; status → `worker_healthy=false`; start → 502 and persisted `failed` | pass |

API tests require PostgreSQL at `SLUICE_DATABASE_URL`
(`postgresql://Sluice:Sluice@localhost:5432/Sluice`, the `postgres` compose
service). Run pytest from `apps/api` so the relative `alembic.ini` resolves.

### Completed this session

- **M7 — deployment lifecycle.**
  - New `deployments` table (migration `911f0a6f947f`): unique name,
    `model_version_id` FK `ON DELETE RESTRICT`, runtime, desired/observed
    state with CHECK constraints, worker endpoint, JSONB runtime config,
    failure reason, health timestamp, created/updated timestamps, indexes.
  - Lifecycle: `pending|stopped|failed → starting → ready|failed`,
    `ready → stopping → stopped|failed`; invalid transitions are 409.
    Row locks serialize concurrent starts/stops; `starting`/`stopping` are
    committed before worker calls and failed on control-plane restart.
  - READY only after `GET {worker_endpoint}/health` returns 200 (503 =
    loading → failed). `GET /status` probes live and reconciles a READY
    deployment to FAILED when its worker is gone.
  - API: create/list (paginated + filters)/read/status/start/stop/delete
    under `/v1/deployments`; 202 for in-progress lifecycle, 502 for unhealthy
    worker.
  - Runtime abstraction: `RuntimeAdapter` protocol plus
    `LlamaCppExternalRuntime` (`manages_processes = False`). No Docker socket
    or command execution is exposed. Start attaches to a healthy worker; stop
    detaches Sluice's association without killing the external process.
  - **O4 resolved:** deleting a model or version referenced by any deployment
    is 409, backed by a `RESTRICT` foreign key; the model→version cascade can
    no longer remove a deployed version, including under concurrent
    deployment creation and model deletion.
  - Decisions D104–D113; roadmap, architecture, and API docs updated.
- Tests added: 25 deployment service unit, 7 runtime adapter unit, 11
  deployment service integration (real PostgreSQL, including concurrency and
  O4), 5 deployment HTTP integration; migration-cycle test covers the new
  table.

### Earlier milestones (carried in)

- M6 registry CRUD (`d036bec`), M5 API keys + router auth (`5895e8a`),
  M4a data plane, M4 registry schema.

### Remaining limitations

- Deployments do not yet change router routing; the data plane still serves
  the static `SLUICE_MODEL_ID` until M10. Start/stop govern the association
  record and health state, not live traffic.
- The P0 runtime cannot launch or terminate workers; a process-managing
  adapter is deferred and must declare `manages_processes = True` when added.
- No background health poller: a READY deployment is reconciled when
  `/status` is read, on start, or at restart recovery.
- `worker_endpoint` is operator-supplied; the control plane does not restrict
  private-network destinations (trusted-operator assumption).

### Next step

M8 — token accounting: capture prompt/completion/total usage per request in
the router (or control plane) tied to key, model, deployment, and time, plus a
usage read API.

---

## How to reproduce the checkpoint

```bash
docker compose up -d postgres
export SLUICE_DATABASE_URL=postgresql://Sluice:Sluice@localhost:5432/Sluice
uv sync --all-packages --all-extras
(cd apps/api && ../../.venv/bin/python -m alembic upgrade head)
(cd apps/api && ../../.venv/bin/python -m pytest tests -q)
.venv/bin/python -m pytest apps/router/tests -q
```

Real-worker lifecycle check:

```bash
docker compose up -d llama-server   # wait for /health 200
# start the API, create a model + version + deployment, POST .../start,
# then GET .../status; stop llama-server and POST .../start again for 502.
```
