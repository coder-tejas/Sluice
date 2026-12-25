# Sluice — Progress

Session log of verified state. Update before ending any implementation
session; never mark work done without a passing test run or live check.

Last updated: 2026-12-25


---

## Checkpoint: M15 complete — managed workers and uploaded artifacts (2026-12-25)

### Verified

| Check | Command | Result |
|---|---|---|
| API tests | `cd apps/api && pytest tests -q` | 177 passed |
| Router tests | `pytest apps/router/tests -q` | 82 passed |
| Worker tests | `cd apps/inference-worker && pytest tests/unit -q` | 9 passed |
| Lint | `ruff check apps/api apps/router apps/inference-worker` | clean |
| Format | `ruff format --check apps/api apps/router apps/inference-worker` | clean |
| Worker image build | `docker compose build llama-worker` | passed |
| Live managed inference | uploaded 469 MiB GGUF through artifact API, started deployment 264 | non-streaming and SSE 200 through router |
| Live stop | `POST /v1/deployments/264/stop` | worker returned 503 idle; cache retained with release path |

### Completed

- `llama_cpp_managed` and `vllm` runtime adapters in the control plane, with
  streaming/batch capability flags, config schemas, allowlisted validation, and
  long-running start timeouts separate from health-probe timeouts.
- New FastAPI worker agent at `apps/inference-worker/src/sluice_worker`:
  authenticated `/internal/start` and `/internal/stop`, `/health`, `/v1/*`
  proxy with streaming, one-active-deployment supervision, process-group stop,
  bounded log tails, and startup timeouts.
- Lease-aware artifact cache: artifact+manifest-digest keys, per-key download
  deduplication, SHA-256 and size verification per file, path traversal and
  symlink rejection, interrupted temp cleanup, capacity/headroom checks, and
  lease-protected LRU eviction.
- Internal authenticated `/v1/artifacts/{id}/worker-download` manifest with
  private-endpoint S3 presigned URLs; browser downloads remain public-facing.
- Control-plane deployment enrichment: managed runtimes require a ready
  artifact and send deployment id, artifact id/format/manifest, model name/task,
  and validated runtime config on start.
- Routing supports `llama_cpp_managed` and `vllm` deployments alongside
  external workers; router capability checks still enforce chat/embeddings.
- Compose adds `llama-worker` on port 8090 with a persistent `modelcache` volume;
  API and worker share the internal token and SeaweedFS internal endpoint.
- Added `sluice_runtime_starts_total` and
  `sluice_runtime_start_duration_seconds{outcome}` metrics.
- Real uploaded-artifact proof: artifact 172 (uploaded-qwen.gguf) was
  materialized into the worker cache, served chat content
  "uploaded model works", and streamed SSE deltas through the router.
- Decisions D187–D193 and ADR-0010 document the boundaries and cache contract.

### Known limitations

- vLLM is contract-tested (allowlisted argv, config rejection, honest
  missing-binary failure) but not live-verified: this host has no CUDA GPU and
  no vLLM binary. The standard worker image includes llama.cpp only.
- One managed deployment may be active per worker endpoint; additional
  deployments need additional worker agents or endpoints.
- The worker cache is local to one agent; shared/distributed weight caching is
  not implemented.
- The local Compose SAML/local store still requires S3-compatible storage for
  worker downloads; local `file://` storage is only for single-host tests.
- Live E2E left test model/version/deployment 264 stopped registered; test API
  key and artifact 172 remain in the local development database.

---
---

## Checkpoint: M14.5 dashboard complete (2026-12-23)

### Verified

| Check | Command | Result |
|---|---|---|
| Dashboard lint | `pnpm --filter @sluice/dashboard lint` | clean |
| Dashboard types | `pnpm --filter @sluice/dashboard typecheck` | clean |
| Unit/component | `pnpm --filter @sluice/dashboard test` | 17 passed |
| Production build | `pnpm --filter @sluice/dashboard build` | passed |
| Real browser E2E | `pnpm --filter @sluice/dashboard test:e2e` | 9 passed |
| Desktop Lighthouse | production server | Performance 90, A11y 100, Best practices 100 |
| Mobile Lighthouse | throttled | Performance 69, A11y 100, Best practices 96 |
| Container | `docker build -f apps/dashboard/Dockerfile .` | passed |
| Compose | `docker compose config -q` | valid |

Real E2E workflows: overview from live control plane, model registration,
browser artifact hash + presigned upload + verification, streaming inference,
stream cancellation, API key create/revoke, command palette, mobile navigation,
and deterministic deployment lifecycle state transitions.

### Completed

- Next.js 15 App Router console at `apps/dashboard`; strict TypeScript,
  Tailwind, Radix/shadcn-style primitives, TanStack Query/Table, React Hook Form,
  Zod, Zustand, Recharts, Monaco, and SSE.
- Server-only control-plane/router/Prometheus proxies; routing snapshot target
  discovery; OpenAPI-generated TypeScript contracts.
- Overview, model registry with versions, direct artifact upload/download,
  deployments, workers, streaming playground, analytics, metrics, API keys,
  settings, and dashboard handbook.
- Planned RAG, agents, fine-tuning, evaluations, logs, and traces pages document
  required backend contracts without simulated behavior.
- Dockerfile, Compose service, Makefile targets, GitHub Actions dashboard CI,
  responsive screenshots, accessibility pass, and measured performance.

### Known limitations

- No dashboard authentication/RBAC; trusted-operator surface.
- Worker hardware, alert-query, log-query, and trace-query APIs do not exist.
- Mobile Lighthouse performance is 69 under throttling; desktop is 90.
- AWS S3 artifact behavior remains unverified as noted in M14.

---

## Checkpoint: M14 complete — universal artifact management (2026-12-22)

### Verified

| Check | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 165 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 82 passed |
| Migration cycle | downgrade base → upgrade head | passed |
| Schema drift | `alembic check` | no new operations |
| Lint / format | `ruff check`, `ruff format --check` | clean, 129 files |
| Compose | `docker compose config -q` | valid |
| Dashboard | 55 PromQL queries against live Prometheus | 55 valid |

### Real storage verification

Local S3-compatible server: SeaweedFS 4.59 (MinIO's open-source server is
archived and no longer distributable). Bucket: private `sluice-artifacts`.

- Uploaded the real 491,400,032-byte Qwen2.5 GGUF through a presigned PUT.
- Create session: 201; direct PUT: 200; complete/verify: 200.
- SHA-256 matched the source bytes; download through a presigned GET matched
  the original SHA-256 and byte count.
- Upload time 1.61 s; completion + verification 1.51 s, approximately
  309.5 MiB/s verification throughput on this host.
- API RSS during verification: 105.8 MiB baseline → 106.5 MiB peak
  (+0.7 MiB), consistent with streaming verification rather than buffering.
- A 6 MiB multipart upload with two 5 MiB-part presigned URLs completed and
  verified.
- A two-file bundle (`config.json`, `weights/model.bin`) uploaded, verified,
  and returned both signed download URLs.

### Live registry/deployment verification

- A managed GGUF artifact backed an immutable model version:
  `artifact_uri=artifact://47`, inherited format/checksum/size.
- Deployment creation for that version succeeded.
- Deleting the referenced artifact returned 409.
- An incomplete artifact could not back a version (422 `not ready`).
- A wrong declared SHA-256 failed completion with 502 and left the artifact
  failed; it could not back a version.
- Cleanup deleted the deployment, version, artifact, and model.
- Chat and embeddings through the router still returned 200 afterward.

### Completed this session

- **Storage abstraction:** `ArtifactStore` contract, S3 backend with private
  verification client and public presigning client, deterministic local
  backend, presigned single/multipart upload and download, streaming SHA-256
  verification, deletion.
- **Durable lifecycle:** `artifacts` and `artifact_uploads` tables, status
  transitions, session expiry, idempotent and serialized completion, abort,
  startup recovery for interrupted verification, deletion state.
- **Integrity:** SHA-256 and size verification against stored bytes; ETags are
  not checksums. Checksums normalized to `sha256:<hex>`.
- **Manifests:** single-file and multi-file bundles with traversal-safe,
  unique relative paths and per-file checksums.
- **Registry integration:** `model_versions.artifact_id` RESTRICT link; managed
  versions inherit verified metadata and use `artifact://<id>`; external URI
  versions remain compatible.
- **Deployment integration:** non-ready artifacts and unsupported bundles are
  rejected before a deployment row is created.
- **Quotas/limits:** per-artifact size, active sessions, storage quota reserved
  under a PostgreSQL advisory lock, part count, verification concurrency, and
  timeout.
- **Metrics:** upload attempts/success/failure, bytes, verification duration,
  storage operation latency/failures, quota rejections, deletions; dashboard
  Artifacts row.
- **Local storage:** SeaweedFS S3-compatible service; MinIO OSS archival
  documented; AWS S3 guide added.
- **Worker cache foundation:** checksum-keyed, atomic, concurrent-download
  deduplication, integrity checks, bounded LRU eviction, and safe cleanup.
- **Concurrency fix:** deployment lifecycle early returns and exception paths
  release row locks instead of holding them until session close, removing the
  concurrent start/stop deadlock that also hung CI.
- **Docs/decisions:** ADR-0009, artifact architecture, threat model updates,
  API reference, runtime/provider matrices, local deployment, AWS S3 guide,
  D171–D183.

### Security guarantees and residual risks

Guaranteed in code:

- Artifacts are never deserialized by the control plane.
- Manifest paths cannot escape the object prefix.
- Buckets are private; presigned URLs are short-lived and never logged.
- Managed versions/deployments require verified artifacts.
- Referenced artifacts cannot be deleted.
- Concurrent completion is serialized; interrupted verification fails closed.

Residual:

- Presigned URLs are bearer credentials until expiry; bucket versioning/object
  lock is not configured by Sluice.
- A client can upload more bytes than declared within a presigned window;
  verification fails, but the object consumes storage until deletion.
- No tenancy or per-project authorization yet; management and download
  endpoints remain trusted-operator surfaces.
- Abandoned multipart uploads are aborted on expiry handling/APIs, but no
  continuous janitor runs.

### Remaining limitations

- AWS S3 is implemented through boto3 but has not been verified against live
  AWS or IAM permissions.
- No content deduplication, server-side encryption policy, lifecycle rules, or
  presigned upload content-length pinning.
- Bundle artifacts are stored and verified but llama.cpp does not support
  bundle execution; deployment returns 422.
- No Hugging Face or remote-HTTPS import yet; no SSRF-exposed importer exists.
- Upload + verification throughput is single-host local S3-compatible storage,
  not a cloud benchmark.
- The earlier CI run on `c502736` hung in its API-test step. Root cause was
  located: deployment lifecycle early returns and exception paths held
  PostgreSQL row locks until the request session closed, deadlocking concurrent
  start/stop tests. Those paths now roll back; the full suite runs clean in
  ~35 s. Remote CI has not been rerun because this work is unpushed.

### Next incomplete milestone

**M15 — vLLM runtime integration**: adapter, capability declaration,
conformance tests, and a real local worker path without claiming GPU support
before verification.

---

## Checkpoint: M13 complete — universal model contracts (2026-12-22)

Baseline note: local HEAD before M13 was `2a926e0` (M12 embeddings), not
`c502736`; M12 was preserved rather than discarded. The M12 local commit had not
been pushed.

### Verified

| Check | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 148 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 82 passed |
| Migration cycle | `test_migration_cycle_from_scratch` (downgrade base → upgrade head) | passed |
| Schema drift | `alembic check` | no new operations |
| Lint | `ruff check apps/api apps/router` | clean |
| Format | `ruff format --check apps/api apps/router` | clean |
| Compose | `docker compose config -q` | valid |

Live stack after rebuilding the API image:

- `GET /v1/runtimes` returned `llama_cpp_external` with tasks
  `text-generation`, `embeddings`; format `gguf`; OpenAI chat/embedding
  protocols; hardware `cpu`.
- Existing models were backfilled to task `text-generation`; existing demo
  version backfilled to `gguf`.
- Creating an `image-classification`/`onnx` version succeeded (metadata is
  stored, not falsely reinterpreted), and deploying it returned 422 with the
  runtime/task/format incompatibility message before any row was written.
- Chat and embeddings both still returned 200 on the demo worker.
- Test resources created for the compatibility check were deleted.

### Completed this session

- **VISION.md** establishes "Any model. Any runtime. Anywhere." and the layered
  platform contract, with explicit support labels and non-goals.
- **Roadmap rebuilt** around universal contracts, artifacts, runtimes,
  providers, scheduling, benchmarking, optimization, training, and platform
  concerns. Completed M1–M12 preserved; M13 added; next is M14.
- **Registry contract (M13):**
  - `models.task` and extensible `models.metadata`.
  - `model_versions.artifact_format`, optional normalized SHA-256 checksum,
    size, and extensible metadata.
  - Conservative derivation from model type and artifact URI, with explicit
    overrides.
  - New Alembic migration with backfills from existing model types, URI
    suffixes, and llama.cpp deployments.
- **Runtime capability contract:** `RuntimeCapabilities` on adapters, consumed
  by `GET /v1/runtimes` and deployment validation. llama.cpp declares only
  verified CPU/GGUF/chat/embeddings capabilities.
- **Compatibility enforcement:** deployment creation rejects unsupported task,
  artifact format, protocol, or task/capability combinations with 422 before
  insert.
- **Architecture docs/ADRs:** universal contracts, runtime matrix, provider
  matrix, threat model, ADR-0006/0007/0008, decisions D163–D170.
- Tests added for artifact derivation, registry metadata/checksum persistence,
  runtime catalogue, and incompatible deployment rejection.

### Performance and cardinality

- Compatibility adds one `models` lookup during deployment creation only. The
  router and inference hot path are unchanged.
- No new metric labels or high-cardinality identifiers. Metadata is returned
  from the API, never used as a metric label.

### Security considerations

- Compatibility checks use declarative metadata; the control plane still never
  downloads, deserializes, or executes artifacts.
- Checksums are normalized only when supplied; no checksum is fabricated.
- Artifact URIs remain untrusted strings. Signature verification, signed
  access, and artifact download isolation remain M14 work.
- Threat model and residual multi-tenancy risks are documented in
  `docs/security/threat-model.md`.

### Remaining limitations

- Compatibility is declaration-based. A correct declaration can still point at
  a broken artifact; runtime probing arrives with artifact management and
  conformance work.
- Metadata contents (license, tokenizer, schemas) are stored but not
  semantically validated yet.
- Artifact formats without a claimed runtime remain non-deployable; there is no
  update endpoint for an existing immutable version.
- Only llama.cpp is Available; vLLM/ONNX/sklearn/container runtimes are
  Planned, not implemented.
- No artifact upload, checksum verification against bytes, storage quotas, or
  signed URLs yet.
- The earlier CI run on `c502736` hung in the API-test step and was cancelled;
  local lint and both suites pass, but remote CI reliability still needs work.

### Next incomplete milestone

**M14 — Universal artifact management**: uploads, checksums, S3/MinIO storage,
signed access, cache/quota foundations, and artifact integrity verification.

---

## Checkpoint: M12 complete — embeddings (2026-12-22)

### Verified

| Check | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 145 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 82 passed |
| Lint | `ruff check apps/api apps/router` | clean |
| Format | `ruff format --check apps/api apps/router` | clean |
| Schema drift | `alembic check` | no new operations (M12 adds no migration) |
| Compose | `docker compose config -q` | valid |
| Alert rules | `promtool check rules` | 10 rules valid |
| Dashboard | all 51 panel PromQL queries against live Prometheus | 51 valid |

Real stack (postgres, api, router, llama-server with `--embeddings
--pooling mean`):

- `/v1/embeddings` returned two 896-dimensional vectors for a two-item input,
  model rewritten to the public id, usage `prompt_tokens=4,total_tokens=4`.
- The persisted usage row recorded `prompt=4, completion=0, total=4`,
  `usage_status=complete`, attributed to deployment 125 / version 142.
- Chat still returned 200 on the same worker after embeddings were enabled.
- A chat-only deployment for a second model rejected embeddings with 503
  `model_unavailable` before any upstream call.
- Stopping the worker produced 502 `upstream_unavailable` for embeddings;
  restarting it restored 200 after cooldown.
- Prometheus exposed
  `sluice_inference_requests_total{operation="embeddings",outcome="success"}`.
- Ten measured samples: embeddings median 65 ms (63–72 ms); chat with
  `max_tokens=8` median 198 ms (146–247 ms). These are single-host CPU
  observations, not benchmarks.
- Router series: 226 after chat + embeddings histograms.

### Completed this session

- **M12 — OpenAI-compatible embeddings.**
  - Router `POST /v1/embeddings` with string/array input validation (max 2048
    array items), streaming rejection, routing/retry/failover through the same
    lease path as chat, public model-id rewriting, and honest usage accounting
    (prompt tokens, zero completion).
  - Shared non-streaming proxy helper removes duplicated retry/accounting code
    between chat and embeddings without changing chat behavior.
  - Deployment capabilities (`runtime_config.capabilities`): `chat`,
    `embeddings`, or both; omitted means chat-only. Invalid lists fail at
    creation. Snapshots carry capabilities and the router filters per
    operation.
  - Registry accepts `model_type=embedding`; capability remains deployment
    state, not inferred from model type.
  - Inference metrics add a bounded `operation` label; dashboard mode panel
    breaks down chat vs embeddings.
  - Demo worker starts with `--embeddings --pooling mean`; bootstrap deployments
    declare both capabilities.
  - Decisions D156–D162, roadmap P1 table, router/API/data-plane/inference
    docs, metrics reference, and dashboard updated.
- Tests: 6 router embeddings/capability tests (success, validation, capability
  rejection, failover, usage shape) plus API capability/snapshot/model-type
  tests.

### Performance and cardinality

- Embedding selection and accounting are in-memory; no new network hop on the
  hot path beyond the existing snapshot refresh.
- The `operation` label has two values. No model, deployment, or input text is
  a metric label.
- Input arrays are capped at 2048 items; single strings are bounded by the
  worker context, not the router.

### Remaining limitations

- The demo uses Qwen2.5-Instruct mean-pooled embeddings to validate the
  technical path, not retrieval quality. Use a model trained for embeddings in
  production.
- `dimensions` and `encoding_format` are forwarded but not interpreted by the
  router; llama.cpp decides support.
- Embeddings are non-streaming by API contract; `stream=true` is rejected.
- Capability is operator-declared, not probed. A worker started without
  embeddings still becomes eligible if the deployment declares them, and the
  first request surfaces the upstream 501.

### Next incomplete milestone

Legacy completions (`POST /v1/completions`, stream and non-stream), the next
open P1 slice in ROADMAP.md.

---

## Checkpoint: M11 complete (2026-12-22)

### Verified

| Check | Command | Result |
|---|---|---|
| Lockfile | `uv lock --check` | resolved, no drift |
| CI lint | `uv run ruff check apps/api apps/router` | All checks passed |
| CI format | `uv run ruff format --check apps/api apps/router` | 111 files already formatted |
| API | `apps/api` → `uv run pytest tests -q` | 143 passed |
| Router | repo root → `uv run pytest apps/router/tests -q` | 76 passed |
| Migration | `uv run alembic upgrade head` | at head |
| Workflow syntax | YAML parse of `.github/workflows/python.yml` | `lint`, `test` jobs |
| Schema drift | `alembic check` | no new operations |

The exact workflow commands were run locally against the compose PostgreSQL
using the CI token. The workflows have not executed on GitHub because M10/M11
are intentionally unpushed; the first push will be the first remote run.

### Completed this session

- **M11 — CI enforcement.**
  - `.github/workflows/python.yml`: a lint job (`ruff check`, `ruff format
    --check`) and a test job with a PostgreSQL 16 service, Alembic migration,
    API pytest, and router pytest. Runs cancel superseded jobs per ref.
  - `uv sync --all-packages --all-extras --frozen` is the single install step;
    the workflow and Makefile use the same commands as local development.
  - Ruff configuration now enforces lint and formatting across both Python
    services with narrow, documented ignores for FastAPI `Depends`, boundary
    broad catches, failure-path blind-exception assertions, and side-effect
    import `noqa`.
  - Fixed the existing lint/format debt this exposed (import order, UTC alias,
    unused imports, unused unpacking) without changing behavior.
  - `make test`, `make lint`, and `make format` are real targets.
  - Decisions D152–D155 and development docs updated.

### Remaining limitations

- Remote GitHub Actions has not run yet; no workflow status is claimed.
- Testcontainers tests need a working Docker daemon; they run on GitHub's
  Ubuntu runner and locally, not in restricted sandboxes.
- CI does not yet build service images, scan containers, or publish artifacts
  (future docker/security workflows).

### Next step

Push M10 + M11 when requested, then P1 work (embeddings/legacy completions,
backpressure, artifact storage).

---

## Checkpoint: M10 complete (2026-12-22)

### Verified

| Suite | Command | Result |
|---|---|---|
| API | `apps/api` → `../../.venv/bin/python -m pytest tests -q` | 143 passed |
| Router | repo root → `.venv/bin/python -m pytest apps/router/tests -q` | 76 passed |
| Schema drift | `alembic check` | no new operations (M10 adds no migration) |
| Compose | `docker compose config -q` | valid |
| Prometheus config | `promtool check config` (container) | valid |
| Alert rules | `promtool check rules` | 10 rules valid |
| Dashboard | all 51 panel PromQL queries against live Prometheus | 51 valid |
| Grafana | dashboard reloaded via provisioning | 39 panels, Routing row present |

Real stack (postgres, api, router, two llama.cpp workers, prometheus,
grafana):

- `bootstrap_demo.py` registered model `qwen2-5-0-5b-instruct`, version
  `1.0.0`, and two READY deployments, then minted keys.
- `/v1/models` advertised the bare id and `@1.0.0` alias from the snapshot.
- Two workers served alternating requests (round-robin) and per-request usage
  rows carried the correct `deployment_id`/`model_version_id` (84/142, 85/142).
- Stopping worker 2: six follow-up requests all returned 200; metrics recorded
  one `transport` attempt and one retry, then cooldown sent traffic to the
  surviving worker. Restarting worker 2 restored round-robin.
- Stopping deployment 85 through the API removed it from the next snapshot
  (`[84]`) and all subsequent usage attributed to deployment 84. Re-running the
  bootstrap restored it.
- Control-plane outage: a warm key kept serving from the last-known-good
  snapshot (200), then recovered after the API restarted. Fail-closed staleness
  is covered by unit tests.
- Streaming through the router returned SSE with the public model id and no
  leaked internal usage event.
- Router series: 188; API series: 129. Routing labels are bounded
  outcome/result vocabularies.

### Completed this session

- **M10 — registry/deployment-driven routing.**
  - API: `RoutingSnapshotService` builds one query over models, versions, and
    READY deployments; validates endpoints; resolves `upstream_model` from
    deployment then version config; emits a stable 16-hex revision. Internal
    `GET /v1/routing/snapshot` with shared internal-token auth; refactored auth
    into `app.core.internal_auth` and endpoint validation into
    `app.services.endpoint`.
  - Router: snapshot models with strict validation, background refresh,
    last-known-good + max-age fail-closed, authoritative empty snapshots,
    atomic replacement, round-robin selection per version, `model@version`
    pinning, in-flight leases, worker cooldown, exclusion on retry, and bounded
    failover before response commitment.
  - Attribution now records the final deployment/version; responses rewrite
    upstream aliases to the requested public model id (JSON and SSE).
  - Removed static `SLUICE_WORKER_URL`/`SLUICE_MODEL_ID`; compose starts the
    router independently of workers and depends on the API; bootstrap script
    and docs cover fresh installs and multi-worker registration.
  - Decisions D142–D151 (O5 resolved), ADR-0005, data-plane/control-plane/
    inference-flow docs, router/API READMEs, routing metrics reference,
    dashboard Routing row, and three routing alerts.
- Tests added: 18 router routing/failover/streaming tests and 5 API snapshot
  tests; existing suites updated to inject routing fixtures.

### Performance and cardinality

- Instrumented non-streaming requests (`max_tokens=8`, real llama.cpp, 12
  samples): 185–369 ms, median 254 ms. Comparable to the M9 median of 261 ms;
  selection and lease bookkeeping are in-memory.
- Snapshot refresh: 10 s interval, observed fetch/parse durations under 10 ms
  for the demo registry. No per-request control-plane call.
- Series counts in the live stack: router 188, API 129. No deployment ids or
  model names become labels.

### Remaining limitations

- Router health is deployment state plus endpoint validation, not continuous
  active probing; a worker that dies between refreshes is bypassed after the
  first failed attempt and cooldown.
- New or removed deployments become visible after one refresh interval (10 s
  default).
- Staleness fail-closed was unit-tested; during the live outage test auth
  expiry also returned 503 before the snapshot max age was reached.
- Several routers poll independently; there is no shared routing cache in P0.
- No routing-affinity or per-version rate limiting.

### Next step

M11 — CI enforcement: lint + pytest with Testcontainers in GitHub Actions.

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
