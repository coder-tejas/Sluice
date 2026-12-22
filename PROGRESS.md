# Sluice — Progress

Session log of verified state. Update before ending any implementation
session; never mark work done without a passing test run or live check.

Last updated: 2026-12-22

---

## Checkpoint: M8 complete (2026-12-22)

### Verified

| Suite | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 129 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 43 passed |
| Migrations | upgrade → downgrade base → re-upgrade (Testcontainers) | pass |
| Schema drift | `alembic check` | no new operations |
| Ruff / format | new and changed files | clean / formatted |

Real inference (llama.cpp via router, OpenAI SDK, API + router running):

- Non-streaming completion with `max_tokens=16`: response usage
  `prompt=35, completion=7, total=42`; ledger row `complete` with the same
  counts, `api_key_id` attributed, deployment/version NULL.
- Streaming without `stream_options.include_usage`: client saw no usage chunk;
  ledger recorded `complete` with `prompt=34, completion=12, total=46`.
- Streaming with `stream_options.include_usage`: client saw the usage chunk;
  ledger recorded `complete` with `prompt=33, completion=12, total=45`.
- Interrupted stream after two chunks: ledger recorded `client_disconnect`,
  `usage_status=incomplete`, NULL tokens.
- Summary matched the ledger (counts and token sums).
- Router with a wrong internal token: inference returned 200, ingestion was
  rejected, no ledger row was created, and the router logged the drop.

### Completed this session

- **M8 — token accounting and usage API.**
  - `usage_records` ledger (migration `4ed3a034ecbf`): unique server-generated
    `request_id`, nullable authoritative attribution with `ON DELETE SET NULL`,
    nullable non-negative token counts, CHECK-constrained usage shape,
    streaming/outcome/status, start/completion/duration, indexes on request id,
    time, model, key, version, deployment.
  - Router accounting: one bounded in-memory queue (default 1000) and one
    worker delivering to the control plane with 3 bounded retries; overflow and
    exhausted retries are logged and counted; shutdown drains for 5 s.
    Delivery is at-most-once (ADR-0003).
  - Streaming: injects `stream_options.include_usage` upstream when the client
    did not request it, parses SSE byte-wise (split events, multiple events per
    chunk, split UTF-8), and withholds the usage-only event from that client.
    Interrupted streams are `incomplete`, never estimated.
  - Ingestion: `POST /v1/usage/events`, token-protected, idempotent by
    `request_id` (200 duplicate / 201 new / 409 conflict, first-write-wins).
  - Queries: `GET /v1/usage/records` (pagination + filters) and
    `GET /v1/usage/summary` (PostgreSQL aggregates).
  - Policy: attempts that reach inference are recorded, including upstream
    errors, timeouts, disconnects, and internal failures; pre-inference
    rejections (bad JSON/model/messages) are not.
  - Decisions D114–D125 and ADR-0003; API, router, architecture, roadmap, and
    API docs updated.
- Fixed the validation error envelope to serialize Pydantic `ctx` values
  (previously a custom validator's `ValueError` caused a 500 instead of 422).
- Tests added: 5 usage service unit, 2 concurrent ingestion integration,
  9 usage API integration, 18 SSE/delivery unit, 14 router accounting
  integration; migration cycle covers `usage_records`.

### Performance observation

Six sequential non-streaming requests (`max_tokens=8`) through the real
llama.cpp worker: accounting-on median 179 ms, accounting-off median 202 ms.
The difference is below CPU inference noise; delivery is asynchronous and the
inference path never waits on the control plane. No benchmark framework was
added.

### Remaining limitations

- Delivery is at-most-once: a router crash loses queued events. Drops are
  logged; exactly-once would need a durable spool or broker (ADR-0003).
- Usage read endpoints inherit the management API's unauthenticated trust
  model; they must be protected before public exposure.
- Deployment and model-version attribution is always NULL until M10 routes by
  deployment; the router does not infer it from the model name.
- No retention or rollup policy yet (O11); rows are kept indefinitely.
- Health/metrics endpoints do not expose accounting counter values; counters
  live in the sink and logs (M9 will expose metrics).
- `worker_endpoint` remains trusted operator input.

### Required integration for later milestones

- **Authentication/multi-tenant:** usage read endpoints need per-key/tenant
  authorization; `api_key_id` is already recorded for future scoping.
- **Dynamic routing (M10):** populate `model_version_id` and `deployment_id`
  from the selected deployment, and keep them authoritative per request.
- **Billing:** cost rates (O10) and retention/rollups (O11) build on the
  ledger without schema changes to request rows.

### Next step

M9 — Prometheus metrics: request/error/latency on router and API, plus
accounting counters (received, persisted, duplicates, retries, dropped, queue
depth) with low-cardinality labels.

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

Real usage check:

```bash
docker compose up -d llama-server          # wait for /health 200
# API on :8000 and router on :8001, both with SLUICE_INTERNAL_TOKEN set;
# create a key, call chat completions (streaming and not), then read
# /v1/usage/records and /v1/usage/summary.
```
