# Sluice — Progress

Session log of verified state. Update before ending any implementation
session; never mark work done without a passing test run or live check.

Last updated: 2026-12-22

---

## Checkpoint: M6 complete (2026-12-22)

### Verified

| Suite | Command (from `apps/api` / repo root) | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 65 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 11 passed |
| Live HTTP | uvicorn on `127.0.0.1:8010`, registry create → version → duplicate 409 → delete 204 → get 404 | as expected |

API tests require PostgreSQL at `SLUICE_DATABASE_URL`
(`postgresql://Sluice:Sluice@localhost:5432/Sluice`, the `postgres` compose
service). Run pytest from `apps/api` so the relative `alembic.ini` resolves for
the Testcontainers migration tests.

### Completed this session

- **M6 — Registry CRUD.** Models and immutable versions over the M4 schema:
  - `POST/GET /v1/models`, `GET/PATCH/DELETE /v1/models/{slug}`
  - `POST/GET /v1/models/{slug}/versions`,
    `GET/DELETE /v1/models/{slug}/versions/{version}`
  - Slug derived from name or supplied explicitly and immutable afterwards.
  - Service-level validation of `model_type` (`traditional_ml|llm`) and
    `runtime` (`sklearn|vllm`), required non-blank `artifact_uri`.
  - Duplicate slug/version → 409, missing → 404, validation → 422.
  - Decisions D97–D103; O2 and O3 resolved, O4 deferred to M7.
  - Unit tests (mocked repositories) plus HTTP integration tests over real
    PostgreSQL; API docs and `apps/api/README.md` refreshed.
- **Milestone tracking.** Added `ROADMAP.md` (P0 M1–M11) and this log, derived
  from `decisions.md` and the actual repository state.

### Earlier milestones (carried in)

- **M5 — API keys + router auth.** Hashed keys, create/list/revoke, internal
  verify; router bearer enforcement with TTL cache and 503/401 split (D91–D96).
- **M4a — Data plane.** Router models/chat-completions/SSE relay, llama.cpp
  compose stack (D50–D71).
- **M4 — Registry schema.** `models` + `model_versions` with constraints.

### Not started

- M7 deployments, M8 token accounting, M9 Prometheus metrics,
  M10 registry-driven routing, M11 CI enforcement.

### Notes / follow-ups

- Deleting a model cascades versions today; M7 must block deletion when a
  deployment references a version (O4).
- `digest.txt` at the repo root is an untracked generated snapshot; it was not
  committed.
- Changes from this session are committed locally and not pushed.

### Next step

Implement M7: a `deployments` table and start/stop/status/delete lifecycle for
a model version, with the control plane delegating worker startup and the
router still serving the static P0 model until M10.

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
