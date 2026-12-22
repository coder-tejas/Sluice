# Sluice — Progress

Session log of verified state. Update before ending any implementation
session; never mark work done without a passing test run or live check.

Last updated: 2026-12-22

---

## Checkpoint: M9 complete (2026-12-22)

### Verified

| Suite | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 137 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 58 passed |
| Schema drift | `alembic check` | no new operations (M9 adds no migration) |
| Prometheus config | `promtool check config` (container) | valid, 1 rule file |
| Alert rules | `promtool check rules` | 7 rules valid |
| Compose | `docker compose config -q` | valid |
| Dashboard | all 45 panel PromQL queries against live Prometheus | 45 valid |
| Grafana | datasource + dashboard via API | provisioned, proxy query returned real data |

Real stack (`docker compose up`: postgres, api, router, llama-server with
`--metrics`, prometheus, grafana):

- All four scrape targets (`prometheus`, `sluice-api`, `sluice-router`,
  `llama-server`) reported `up`.
- Non-streaming + streaming + interrupted inference through the OpenAI SDK.
- Prometheus returned: inference `success` (non-stream) 1, `success` (stream) 1,
  `client_disconnect` 1; TTFT count 2, sum ~0.241 s; completion tokens 24;
  prompt tokens 65; stream interruptions 1; accounting created 3, delivered
  (persisted) 3, queue depth 0; API persisted 3.
- Router HTTP histogram received 3 observations and in-flight returned to 0.
- Worker down: client received 502 (`upstream_unavailable`); Prometheus showed
  `sluice_router_upstream_errors_total{reason="transport"}` (SDK retries
  explain three attempts for one logical request).
- Accounting rejected (router with wrong internal token): inference succeeded,
  `sluice_accounting_delivery_failures_total{reason="rejected"}` = 1.
- Grafana datasource `sluice-prometheus` → `http://prometheus:9090`;
  "Sluice Overview" dashboard loaded with 32 panels; proxy query returned 24
  completion tokens.

### Completed this session

- **M9 — Prometheus metrics and observability.**
  - Router: ASGI middleware for HTTP requests/duration/in-flight (covers auth
    failures and streaming lifetimes), upstream counters/timing/errors/timeouts,
    inference requests/duration/TTFT/token counters/throughput/in-flight/
    interruptions/usage-unavailable, and accounting delivery counters, queue
    depth/capacity, and delivery timing.
  - API: ASGI middleware with normalized full route templates, error-type
    counters, explicit DB-operation timing, usage ingestion outcomes, and
    deployment operation/transition/health-probe metrics.
  - `/metrics` on both services; per-app registry for router (repeat-safe
    factory), single module registry for API.
  - Prometheus scrape jobs for API, router, llama.cpp (`--metrics`), and
    itself; 7 development alert rules; Grafana datasource and a 32-panel
    overview dashboard provisioned as code.
  - Decisions D126–D141, ADR-0004, metric reference
    (`docs/operations/metrics.md`), observability runbook, service READMEs,
    and architecture notes.
- Fixed the router Docker image: `structlog` was imported since M8 but missing
  from `apps/router/pyproject.toml`, so the container failed to start.
- Tests added: 12 router metrics tests plus 2 SSE TTFT cases, 9 API metrics
  integration tests; existing suites unchanged.

### Performance and cardinality

- Instrumented non-streaming requests (`max_tokens=8`, real llama.cpp, 6
  samples): 184–502 ms, median 261 ms. The M8 baseline was 179 ms on an idle
  host; this run shared the machine with Prometheus/Grafana, and the sample is
  too small to attribute a difference. Instrumentation is in-memory counter
  and histogram updates; no inference path waits on metrics.
- Series counts in the live stack: router 162, API 93.
- Labels are fixed vocabularies; there is a test proving arbitrary paths do not
  become labels, and route templates are normalized to `/v1/...` forms.

### Remaining limitations

- Metrics endpoints are unauthenticated and share the service ports; keep them
  internal in production.
- No inter-token latency metric: SSE chunks do not map to tokens (D132).
- TTFT is only observed for streaming and includes queue/connection time.
- Deployment state gauges are intentionally absent; counts would go stale after
  restart and race transitions.
- Alert thresholds are development defaults, not SLOs.
- `sluice_api_errors_total{type="server"}` counts HTTP-status errors; actual
  unhandled exceptions are counted as `unhandled`.
- The router image dependency gap means images must be rebuilt after
  dependency changes; CI should build the image in M11.

### Required changes for M10 dynamic routing

- Add deployment/model labels only as bounded values if needed; a target
  deployment id must not become a label.
- Make the router load routing state from registry/deployments and record the
  selected `model_version_id`/`deployment_id` in usage events.
- Consider per-deployment routing outcome metrics with bounded deployment
  *names* only if the operator vocabulary is small; otherwise aggregate.
- Ensure TTFT/token metrics attribute correctly when multiple workers serve
  one model id.

### Next step

M10 — registry/deployment-driven routing (O5): router selects a ready
deployment/worker instead of the static `SLUICE_MODEL_ID`, using deployment
state and health, with attribution filled into usage events.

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

Observability stack:

```bash
docker compose up -d
open http://127.0.0.1:9090  # Prometheus
open http://127.0.0.1:3000  # Grafana (admin/admin)
```
