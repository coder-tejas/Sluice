# Sluice — Architecture & Implementation Decisions

Living record of decisions made while building Sluice (formerly scaffolded as
ModelForge). Status values: **Implemented** (in the repo), **Accepted** (agreed,
not built yet), **Deferred** (explicitly out of current scope), **Open**
(unresolved, needs a call before dependent work).

Last updated: 2026-12-22.

---

## 1. Product and scope

- **D1. Sluice is an OpenAI-compatible model hosting platform.** Core value is
  a drop-in `base_url` swap for the official OpenAI clients, backed by real
  local inference. Status: Accepted.
- **D2. Build vertical slices, data plane first.** The demo-critical path is
  `client → router → llama-server → response`. Registry UI/API, auth, billing,
  and dashboards come after the data plane works. Status: Accepted.
- **D3. Scope is deliberately staged P0 → P1 → P2.**
  - P0: chat completions (stream + non-stream), `GET /v1/models`, OpenAI
    errors, registry CRUD, deployments (start/stop/delete/status), routing,
    llama.cpp worker, API keys, token accounting, core Prometheus metrics.
  - P1: embeddings, legacy completions, sampling params, tool calling, JSON
    mode, load balancing, queues/backpressure, MinIO artifacts, usage API,
    Grafana dashboards, benchmark, dashboard.
  - P2: `n`, logprobs, cancellation, vision, canary, caching, OTel, CLI, k8s,
    Terraform, eval harness.
  Status: Accepted; P0 is the resume-project target.
- **D4. Honest scope rule.** No feature is claimed as done unless it is
  implemented and verified. Docs mark unimplemented areas as such instead of
  aspirational language. Status: Implemented as a working rule.

## 2. Repository and service layout

- **D5. Monorepo with independent services.** `apps/api` is the control plane;
  `apps/router` is a separate data-plane service; `apps/inference-worker` stays
  a scaffold for now; shared Python packages go in `packages/python/*`.
  Status: `apps/api` and `apps/router` implemented, worker scaffold-only.
- **D6. Control plane and data plane are separate processes.** The API owns
  PostgreSQL and management operations; the router owns model traffic and has
  no database dependency. This keeps the hot path free of DB coupling and lets
  them scale/fail independently. Status: Accepted.
- **D7. Ports:** API `:8000`, router `:8001`, llama-server `:8080` (raw worker,
  used for debugging), PostgreSQL `:5432`. Status: Implemented/Agreed.
- **D8. `apps/inference-worker` is not used in P0.** A wrapper
  earns its place only when ONNX, artifact download, registry-driven config, or
  heartbeats arrive. `llama-server` itself is the P0 worker. Status: Superseded
  by D187 once uploaded-artifact materialization became the next slice.
- **D9. One workspace, one lockfile.** `uv` workspace members are
  `apps/api`, `apps/router`, and `packages/python/*`; each app has its own
  `pyproject.toml` (hatchling build backend). The API package is `app`; the
  router package is `sluice_router` to avoid a duplicate top-level `app`
  package in the shared workspace venv. Status: Implemented.

## 3. Language and stack

- **D10. Python 3.12+.** Code must run on the repo's `requires-python`.
  Status: Implemented.
- **D11. FastAPI + Pydantic v2 + uvicorn** for both HTTP services. Status:
  Implemented (API), accepted (router).
- **D12. SQLAlchemy 2.x async with `asyncpg`** for the application path, and a
  separate synchronous engine using `psycopg` for Alembic. Async in the app,
  sync where migrations need it. Status: Implemented.
- **D13. PostgreSQL 16** is the metadata store. Model weights do not live in
  PostgreSQL; they live in object storage and are referenced by URI.
  Status: Implemented for schema.
- **D14. `structlog` for structured logging**, JSON-style key/event pairs, with
  request ID bound into context. Status: Implemented.
- **D15. No new dependency without justification.** Standard library or an
  already-installed dependency is preferred. Status: Working rule.
- **D16. `httpx` is the upstream HTTP client** for the router because it
  supports both regular and streaming requests with one client.
  Status: Accepted.

## 4. Configuration

- **D17. All Python service config uses `pydantic-settings` with env prefix
  `SLUICE_`.** Missing required values fail at startup; unknown env vars are
  ignored (`extra="ignore"`). Status: Implemented.
- **D18. Settings are cached per process** (`lru_cache`) and read once at app
  creation. Status: Implemented.
- **D19. Router config is environment-only** — `SLUICE_WORKER_URL`,
  `SLUICE_MODEL_ID`, `SLUICE_UPSTREAM_TIMEOUT`. No DB, no config file.
  Status: Accepted.
- **D20. Upstream timeout is long (300 s)** because CPU generation is slow;
  connect timeout stays short (10 s). Status: Accepted.
- **D21. `.env` is supported locally but real config comes from the
  environment** (Compose or deployment platform). Status: Implemented.

## 5. Database schema and modeling conventions

- **D22. Integer primary keys, not UUIDs.** The repository had no UUID
  convention; matching the existing `system_metadata` table was preferred over
  introducing one. Trade-off: distributed ID generation and public-ID opacity
  are lost. Status: Implemented. **Open:** if external IDs are needed, do it
  before registry data exists or add a separate public identifier column.
- **D23. Timestamps are `DateTime(timezone=True)` with
  `server_default=func.now()`.** The database is authoritative for creation
  time. Status: Implemented.
- **D24. String lengths are explicit** (`String(128)`, `String(32)`,
  `String(64)`); long free text uses `Text`. Status: Implemented.
- **D25. Structured config is `JSONB` with a server default of `'{}'`** and a
  Python-level `dict` default. Status: Implemented (`model_versions.runtime_config`).
- **D26. Foreign keys use `ON DELETE CASCADE` where the child cannot exist
  without the parent**, paired with ORM `cascade="all, delete-orphan"`.
  Status: Implemented (`model_versions.model_id`).
- **D27. Constraint naming is explicit** for composite constraints
  (`uq_model_versions_model_id_version`). Status: Implemented.
- **D28. Registry is two tables.** `models` is the stable logical identity;
  `model_versions` holds immutable artifacts. A new artifact means a new
  version, never an update to an existing version. Status: Implemented.
- **D29. `models.slug` is unique and is the public identifier**; `name` is
  display text and may change. Status: Implemented.
- **D30. `(model_id, version)` is unique**, so version strings are scoped per
  model. Status: Implemented.
- **D31. `model_type` and `runtime` are plain strings, not DB enums or CHECK
  constraints.** ADR-0002 lists `traditional_ml`/`llm` and `sklearn`/`vllm`,
  but validation is deferred to the service/API layer to avoid a migration per
  new runtime. Status: Implemented; service-layer validation added in M6 (D99).
- **D32. `artifact_uri` is NOT NULL.** Registering a version requires a
  location. Consequence: upload-before-register is assumed. Status:
  Implemented; revisit if "registered but not uploaded" becomes a real state.
- **D33. Deployments are a separate table**, not part of the registry slice.
  ADR-0002 names it, and M7 now implements it (`deployments`).
  Status: Implemented.
- **D34. MySQL/SQLite are not supported.** JSONB, `psycopg`, and the test setup
  assume PostgreSQL. Status: Accepted.
- **D35. Schema evolution is additive.** Applied migrations are never edited or
  rewritten; corrections are new migrations. Status: Implemented as policy.

## 6. Migrations

- **D36. Alembic owns the schema; `create_all` is not run at application
  startup.** Status: Implemented.
- **D37. `alembic/env.py` imports every model module explicitly** so
  autogenerate sees complete metadata. Status: Implemented.
- **D38. The Alembic URL always comes from `SLUICE_DATABASE_URL`**, not from
  `alembic.ini`. Status: Implemented.
- **D39. Migrations are generated with autogenerate, then reviewed by hand**
  before applying. Status: Implemented.
- **D40. `alembic check` is part of verification**: a clean result proves the
  models and migrations agree. Status: Implemented.
- **D41. Migrations are applied only to local/dev databases in this project.**
  No production database is touched. Status: Implemented as policy.
- **D42. Migration cycle (upgrade → downgrade → upgrade) is tested on a blank
  Testcontainers database.** Status: Implemented.

## 7. HTTP API conventions

- **D43. Versioned routes live under `/v1`.** Health/readiness also live under
  `/v1` for consistency (`/v1/health`, `/v1/health/ready`, `/v1/db/ping`).
  Status: Implemented.
- **D44. Control-plane errors use one envelope:**
  `{"error": {"code", "message", "request_id"}}`, including validation errors;
  the request ID is echoed in the response header `X-Request-ID`.
  Status: Implemented.
- **D45. Data-plane errors use the OpenAI envelope:**
  `{"error": {"message", "type", "param", "code"}}`. The two envelopes are
  deliberately different because OpenAI SDKs parse the latter.
  Status: Accepted for router.
- **D46. OpenAI-compatible status codes:** 400 invalid request, 401
  unauthenticated, 404 `model_not_found`, 429 rate limit, 500 server error,
  502 upstream unavailable. Status: Accepted.
- **D47. Request IDs are generated per request if absent, logged, bound to
  structured logs, and returned in `X-Request-ID`.** Status: Implemented.
- **D48. Metadata CRUD is a small real feature used to prove the
  schema/service/repository/API layers**, not a permanent product surface.
  Status: Implemented.
- **D49. Layering is schema → repository → service → route.**
  `system_metadata` and the model registry both have the full stack. Status:
  Implemented.

## 8. Data plane (M4a)

- **D50. M4a slice is exactly:** `GET /v1/models`, non-streaming
  `POST /v1/chat/completions`, SSE streaming for the same endpoint, and
  OpenAI-shaped errors. Status: Accepted, not implemented.
- **D51. No auth, registry lookup, deployments, metrics, or worker wrapper in
  M4a.** One static model selected by `SLUICE_MODEL_ID`. Status: Accepted.
- **D52. The router forwards the request body verbatim.** This preserves
  `temperature`, `top_p`, `max_tokens`, `stop`, `seed`, penalties, and tool
  definitions without per-parameter code. Status: Accepted.
- **D53. `GET /v1/models` returns the OpenAI list shape** with one entry:
  `id = SLUICE_MODEL_ID`, `object = "model"`, `owned_by = "sluice"`.
  Status: Accepted.
- **D54. The worker is launched with `--alias $SLUICE_MODEL_ID`** so its
  responses carry the public model id. This avoids rewriting SSE chunks on the
  router. Status: Accepted.
- **D55. Streaming is a raw byte relay**, not a re-framing of SSE. The router
  yields upstream chunks unchanged and lets llama.cpp terminate with
  `data: [DONE]`. Status: Accepted.
- **D56. Streaming responses set `Cache-Control: no-cache` and
  `X-Accel-Buffering: no`.** Status: Accepted.
- **D57. The streaming response owns the upstream connection.** Open the
  stream with `client.send(..., stream=True)`, check the status, then hand the
  still-open response to a generator that closes it in `finally`. You cannot
  return a `StreamingResponse` from inside `async with client.stream(...)`.
  Status: Accepted.
- **D58. Upstream error bodies are read before hand-off and passed through**
  if they are already OpenAI-shaped; otherwise they are wrapped in the OpenAI
  envelope. Status: Accepted.
- **D59. Transport errors become 502 `upstream_unavailable`.** Status: Accepted.
- **D60. The router has no database and no dependency on `apps/api`.**
  Status: Accepted.
- **D61. The router is injectable for tests:** `create_app(transport=...)`
  accepts an `httpx.AsyncBaseTransport`, so contract tests run without a
  model server. Status: Accepted.
- **D62. Router tests use the official `openai` client (test-only dependency)
  against a stub FastAPI upstream via `httpx.ASGITransport`.** Use
  `AsyncOpenAI` because `ASGITransport` is async-only. Status: Accepted.
- **D63. No pytest-asyncio dependency is introduced;** router tests wrap async
  tests in `asyncio.run`, matching the existing API test style. Status: Accepted.

## 9. Inference runtime and local stack

- **D64. Real llama.cpp `llama-server`, no fake inference.** Status: Accepted.
- **D65. Development model is Qwen2.5-0.5B-Instruct GGUF, Q4_K_M**, chosen for
  CPU speed and size (a few hundred MB). Status: Accepted; throughput not yet
  verified.
- **D66. The model is baked into a small `docker/llama` image at build time**
  so `docker compose up` has no runtime download step. Trade-off: larger image,
  needs network during build. Status: Accepted.
- **D67. llama-server runs with `--ctx-size 4096`, `--threads 4`,
  `--alias <model id>`.** Status: Accepted.
- **D68. llama-server's `/health` is the readiness signal** (503 while loading,
  200 when ready); the router waits on `service_healthy`. Status: Accepted.
- **D69. Docker Compose is the local orchestration** (PostgreSQL, API, Redis,
  MinIO, Prometheus, Grafana; plus llama-server and router in M4a). Compose is
  explicitly not production architecture; its services map to AWS managed
  services in production. Status: Implemented for existing services.
- **D70. CPU-only dev box.** GPU/CUDA support is optional and later. Status:
  Accepted.
- **D71. Demo guidance: always pass `max_tokens`** so CPU generation stays
  bounded; streaming is the preferred demo. Status: Accepted.

## 10. Auth, metering, observability

- **D72. API keys are stored hashed, never plaintext**, shown once at creation.
  Status: Deferred (P0 next).
- **D73. Bearer auth will be enforced in the router**, not the control plane
  only, because that is the public data path. Status: Deferred.
- **D74. Token accounting is per request: prompt, completion, total**; usage
  rows are attributed to key, model, project, and time bucket. Status:
  Implemented in M8 (D114–D124); project attribution still deferred.
- **D75. Prometheus `/metrics` on router and workers; Grafana dashboards are
  provisioned as code.** Status: Deferred; compose placeholders exist.
- **D76. Metrics to expose first:** request count, error count, latency
  histograms, time to first token, tokens/sec, in-flight requests, queue depth.
  Status: Deferred.
- **D77. OpenTelemetry and request-log capture are P1/P2**, with prompt
  capture opt-in and redacted. Status: Deferred.
- **D78. Redis is for rate limits, queues, and exact-match cache** — none
  implemented yet. Status: Deferred.

## 11. Testing strategy

- **D79. Unit tests mock repositories (no DB); integration tests use real
  PostgreSQL.** Status: Implemented.
- **D80. Integration tests use Testcontainers PostgreSQL** for schema,
  constraint, repository, service, and migration-cycle checks.
  Status: Implemented.
- **D81. A dedicated dev-PostgreSQL test path exists** for faster local runs;
  the same tests are run against `SLUICE_DATABASE_URL` when containers are
  undesired. Status: Implemented.
- **D82. Contract tests target the OpenAI wire contract, not model quality.**
  A stub upstream keeps them fast and deterministic. Status: Accepted.
- **D83. A real-model compose smoke test is optional and marked slow.**
  Status: Accepted.
- **D84. Test dependencies live in a `test` extra; `dev` includes both test
  and ruff.** Plain `uv sync` prunes extras, so test runs use
  `uv sync --extra test`. Status: Implemented.
- **D85. `ruff` is the linter/formatter** (line length 88, target Python 3.12).
  Status: Implemented.
- **D86. CI should run lint and pytest (unit + Testcontainers) once the
  pipeline is wired.** Currently CI only compiles Python. Status: **Open /
  pending cleanup.**

## 12. Naming, docs, and repo hygiene

- **D87. Public product name in code/packages is Sluice** (`sluice-api`,
  `sluice-router`), while some scaffold paths still say `modelforge`
  (legacy). Renaming those is cosmetic and not blocking. Status: Open.
- **D88. Architecture decisions that are broad enough get an ADR** in
  `docs/adr/`; implementation-level calls are recorded here.
  Status: Implemented (ADR-0001 monorepo, ADR-0002 registry).
- **D89. `decisions.md` is the single running log**; it is updated when a
  decision is made or reversed, not rewritten to look consistent.
  Status: Implemented.
- **D90. Root `README.md`, `apps/api/README.md`, and the root `Makefile` are
  stale** ("scaffold only", `make test` PENDING, `helm-lint` points at a
  nonexistent chart). Fixing them is a known cleanup item, not a design
  question. Status: Open.

## 13. API keys and router auth

- **D91. API keys are 256-bit random and stored as SHA-256.** High-entropy
  secrets do not need a slow KDF; Argon2 is for low-entropy user passwords.
  The raw key is only returned once, at creation. Status: Implemented.
- **D92. The router authorizes via the control plane**, `POST /v1/auth/verify`,
  with a 30 s TTL cache. The data plane stays database-free. Status:
  Implemented.
- **D93. Control-plane unreachable on a cache miss is 503, not 401.** A 401
  would blame the user's key for an infrastructure failure. Status: Implemented.
- **D94. No "disable auth" flag.** A toggle is how a staging box ends up open.
  Status: Implemented as policy.
- **D95. `model_allowlist`, `last_used_at`, and `project_id` are deferred**
  to the rate-limit/quotas slice. Status: Deferred.
- **D96. Revocation is soft** (`revoked_at`), so history survives and the cache
  TTL bounds how long a revoked key keeps working. Status: Implemented.

## 14. Model registry CRUD (M6)

- **D97. The registry slice is plain CRUD over `models` + `model_versions`.**
  No deployment state, no artifact upload, no runtime probing. Those arrive in
  M7 and the P1 upload flow. Status: Implemented.
- **D98. `slug` is derived from `name` when the caller omits it**, by
  lowercasing and collapsing every non-alphanumeric run to `-`. An explicit
  slug is accepted if it matches `^[a-z0-9]([a-z0-9-]*[a-z0-9])?$`; the slug
  is immutable afterwards because it is the resource path. Status: Implemented.
- **D99. `model_type` and `runtime` are validated in the service layer**
  against closed sets (`traditional_ml|llm`, `sklearn|vllm`) and in request
  schemas as `Literal`s. The database keeps plain strings (D31), so adding a
  runtime is a code change, not a migration. Status: Implemented; O2 resolved.
- **D100. `artifact_uri` is required, non-blank, and at most 2048 characters.**
  It is stored as given; reachability is not checked at registration. This
  keeps upload-before-register (D32) while leaving room for a future upload
  flow. Status: Implemented; O3 resolved.
- **D101. Versions are immutable.** `PATCH /v1/models/{slug}` changes only
  `name` and `description`; changing an artifact means registering a new
  version. Status: Implemented.
- **D102. Deleting a model hard-deletes it and cascades its versions.**
  Deployment-aware blocking is deferred until deployments exist (O4).
  Status: Implemented for M6; revisit in M7.
- **D103. Registry routes** live in the control plane under `/v1/models`:
  model create/list/read/update/delete and version create/list/read/delete.
  Missing resources are 404, duplicates 409, validation 422. Status:
  Implemented.

## 15. Deployment lifecycle (M7)

- **D104. A deployment targets exactly one immutable model version.**
  `deployments.model_version_id` is a `RESTRICT` foreign key, so a deployed
  version (and, through the registry cascade, its model) cannot be deleted.
  Status: Implemented; O4 resolved.
- **D105. Intent and observation are separate columns.** `desired_state` is
  `ready` or `stopped`; `observed_state` is `pending`, `starting`, `ready`,
  `stopping`, `stopped`, or `failed`. Both are `CHECK`-constrained in
  PostgreSQL. A deleted deployment leaves no routing record; `RESTRICT` is
  the only cross-domain constraint. Status: Implemented.
- **D106. Transitions are** `pending|stopped|failed → starting → ready|failed`,
  `ready → stopping → stopped|failed`, and `starting → failed` on a crash.
  Everything else is a 409. `starting`/`stopping` are committed before the
  worker call, so a control-plane restart can fail them instead of leaving a
  half-finished transition; startup recovery does exactly that. Status:
  Implemented.
- **D107. Transitions are serialized with `SELECT ... FOR UPDATE`** on the
  deployment row. Concurrent starts observe `starting` and return 202 without
  starting a second probe; concurrent stops observe `stopping` and do the
  same. No check-then-write race can produce an invalid state. Status:
  Implemented.
- **D108. READY is only ever reported after the runtime adapter reports the
  worker healthy.** Repeated start on a READY deployment re-probes; a live
  status request also probes and reconciles a READY deployment to FAILED when
  the worker is down. Plain reads return the last observed state plus
  `last_health_check_at`. Status: Implemented.
- **D109. The P0 runtime is `llama_cpp_external`: Sluice does not own the
  worker process.** Start verifies `/health` (200 ready, 503 loading) and
  attaches the endpoint; stop detaches Sluice's association without killing
  the process. The adapter declares `manages_processes = False`; no Docker
  socket or arbitrary command execution is exposed. A process-managing adapter
  can implement the same interface and declare `True` later. Status:
  Implemented for external workers; process control deferred.
- **D110. Worker endpoints must be absolute `http(s)` URLs** with no
  credentials, query, or fragment, and at most 512 characters. Validation is
  service-level so every caller shares it. Status: Implemented.
- **D111. Deployment names are unique.** A duplicate is 409, including the
  race won by the unique index rather than the pre-check. Status: Implemented.
- **D112. Deletion requires a non-active deployment** (`pending`, `stopped`,
  or `failed`). READY, STARTING, and STOPPING return 409 so operators stop
  first; failed deployments are deletable because no worker is trusted to be
  serving. Status: Implemented.
- **D113. Deployment API surface** lives under `/v1/deployments`: create,
  list (paginated, filter by version and observed state), read, status, start,
  stop, delete. Lifecycle calls return 200 with the deployment, 202 while a
  request is already in progress, 502 when the worker does not become healthy,
  and 409 for invalid transitions. Status: Implemented.

## 16. Usage accounting (M8)

- **D114. One ledger row per inference request.** `usage_records.request_id`
  is a router-generated UUID hex, unique in the database, which makes
  ingestion idempotent. The router never reuses or accepts a client-supplied
  accounting id. Status: Implemented.
- **D115. NULL means unknown, zero means zero.** Token columns are nullable
  and `CHECK`-constrained so `complete` rows carry consistent prompt,
  completion, and total counts, while every other status carries NULL tokens.
  Unknown usage never becomes zero. Status: Implemented.
- **D116. Attribution is authoritative or absent.** `api_key_id` comes from
  the verified key; `model_version_id` and `deployment_id` are recorded only
  when the request path knows them. The static router leaves both NULL and
  never infers a deployment from the model name. Status: Implemented; dynamic
  routing will populate them in M10.
- **D117. Usage survives attribution deletion.** FKs to keys, versions, and
  deployments use `ON DELETE SET NULL`; token history remains queryable and
  accounting rows never block registry or deployment deletion. Status:
  Implemented.
- **D118. Delivery is asynchronous and at-most-once.** The router owns a
  bounded queue (default 1000 events) drained by one background worker that
  POSTs to the control plane, with three attempts and exponential backoff.
  Queue overflow and exhausted retries are logged and counted, never silently
  dropped. Shutdown drains for up to 5 s. A crash loses queued events; this is
  documented, not claimed to be exactly-once. Status: Implemented.
- **D119. Ingestion is internal and token-protected.** `POST /v1/usage/events`
  requires `X-Internal-Token` matching `SLUICE_INTERNAL_TOKEN`; when the token
  is unset the endpoint returns 503 and the router logs accounting disabled.
  Status: Implemented.
- **D120. Streaming usage without changing client semantics.** When the client
  did not request `stream_options.include_usage`, the router adds it upstream
  and strips the usage-only event from the relay. SSE parsing is byte-buffered
  (split events, multiple events per chunk, split UTF-8) and forwards original
  bytes for everything else. No token estimation from characters. Status:
  Implemented; verified against llama.cpp.
- **D121. Interrupted streams are incomplete.** A disconnect before the final
  usage event records the outcome with `usage_status = incomplete` and NULL
  tokens. A clean `[DONE]` without usage records `unavailable`. Status:
  Implemented.
- **D122. Ingestion is first-write-wins.** An identical retry returns 200 with
  `duplicate: true`; a conflicting event for the same request id returns 409
  and never overwrites the stored record. Status: Implemented.
- **D123. Which requests are recorded:** every request that reaches inference
  (success, upstream error, timeout, disconnect, internal failure). Requests
  rejected before inference (invalid JSON, wrong model, missing messages) are
  not recorded. Status: Implemented.
- **D124. Usage reads aggregate in PostgreSQL.** `/v1/usage/records` is
  paginated and filterable; `/v1/usage/summary` returns counts and token sums.
  Time ranges use UTC with `start` inclusive and `end` exclusive. Read
  endpoints are currently part of the unauthenticated management API and must
  be protected before public exposure. Status: Implemented.
- **D125. No automatic retention yet.** Usage rows are kept indefinitely in
  M8; a retention/rollup policy is a separate decision. Status: Open (O11).

## 17. Observability (M9)

- **D126. `prometheus-client` is the only metrics dependency.** The router
  builds a fresh registry per application instance so repeated `create_app`
  calls in tests never re-register metrics; the API uses one module-level
  registry because it is a single process. Both expose `GET /metrics` in
  Prometheus text format. Status: Implemented.
- **D127. Labels are closed sets only.** HTTP labels use matched route
  templates (full path recovered from the mounted prefix by matching, never
  the raw URL), plus method and status. Outcomes, reasons, runtimes, and state
  names are fixed vocabularies. Request ids, key ids, deployment ids, endpoints,
  exception text, and user input never become labels. Status: Implemented.
- **D128. Router HTTP metrics are measured at the ASGI layer.** One middleware
  counts every request (including auth failures and 404s), keeps the in-flight
  gauge accurate, and finishes duration only after the response body — for
  SSE, after the stream completes. Status: Implemented.
- **D129. TTFT is the first non-empty generated content event.** Role-only
  chunks, empty deltas, finish-only chunks, and usage-only events do not start
  the timer. The measurement includes request handling, queueing, and upstream
  connection time. Non-streaming responses never record TTFT. Status:
  Implemented.
- **D130. Token counters come only from authoritative runtime usage.** Missing
  or interrupted usage increments
  `sluice_inference_usage_unavailable_total{status}` and never adds zero or
  estimated tokens. Status: Implemented.
- **D131. Per-request generation throughput** is
  `completion_tokens / (request_duration - TTFT)` when TTFT exists, otherwise
  the full request duration; it is a histogram, not a fabricated aggregate.
  Status: Implemented.
- **D132. Inter-token latency is not exposed.** SSE chunks can contain zero,
  one, or several tokens, so a chunk-derived metric would be mislabelled.
  Status: Deferred until token timestamps exist.
- **D133. Accounting metrics mirror the bounded sink** (created, enqueued,
  delivered by result, attempts, retries, dropped/failures by bounded reason,
  queue depth/capacity, delivery duration). Queue depth excludes the event in
  flight; attempts count HTTP calls, not unique events. Status: Implemented.
- **D134. Control-plane metrics are ASGI-level plus explicit DB spans.**
  Route labels are normalized to full templates; database timing is only
  instrumented for the readiness check and usage ingestion rather than a
  global SQLAlchemy hook. Status: Implemented.
- **D135. Usage ingestion distinguishes persisted, duplicate, conflict,
  rejected-by-reason, and persistence errors.** `persisted` increments only
  after the transaction commits. Status: Implemented.
- **D136. Deployment metrics cover operations, transitions, and health
  probes** with bounded labels. No deployment-count or per-state gauge is
  exposed because it would go stale after a restart and race concurrent
  transitions. Recovery after a restart is not split into per-state
  transitions. Status: Implemented.
- **D137. Prometheus scrapes API, router, llama.cpp, and itself** every 15 s
  with a 5 s timeout. llama.cpp runs with `--metrics`; without the flag its
  `/metrics` returns 501 and the target is down. Status: Implemented.
- **D138. Grafana datasource and dashboard are provisioned as code.**
  Dashboard queries use `rate`/`increase` for counters and
  `histogram_quantile` on `_bucket` series; all 45 panel queries were validated
  against live Prometheus, and the datasource returns real data. Status:
  Implemented.
- **D139. Alert rules are development defaults, not SLOs.** They cover
  API/router availability, sustained inference error ratio, dropped accounting
  events, accounting queue pressure, upstream timeout rate, and worker
  health-probe failures, with idle-safe expressions. Status: Implemented.
- **D140. Metrics endpoints are internal and unauthenticated**, like the
  management API today. Production must keep them off public ingress. No
  prompts, responses, keys, tokens, or exception text are exposed. Status:
  Implemented; deployment hardening is out of scope.
- **D141. Metrics are additive and require no schema migration.** Status:
  Implemented.

- **D142. The control-plane routing snapshot is the router's only routing
  authority.** `GET /v1/routing/snapshot` returns registered models, their
  versions (with a ready flag), and only READY deployments. The router never
  opens a database connection and never performs a synchronous control-plane
  lookup per inference request. Status: Implemented.
- **D143. The snapshot is internal-token protected and contains no secrets.**
  It carries public slugs, numeric ids, runtime names, validated worker
  endpoints, and an optional upstream alias. It never carries API keys,
  prompts, artifact URIs, descriptions, or deployment failure text. Status:
  Implemented.
- **D144. A version is ready only when at least one usable deployment exists.**
  The control plane marks a version ready when a deployment is both
  `observed_state=ready` and `desired_state=ready`, uses the supported
  `llama_cpp_external` runtime, and has a valid absolute http(s) endpoint with
  no credentials, query, or fragment. A ready deployment with an unsupported
  runtime, malformed endpoint, or mismatched model/version is omitted. Status:
  Implemented.
- **D145. Upstream model aliasing is explicit and optional.** The router sends
  `upstream_model` from deployment `runtime_config`, falling back to version
  `runtime_config`, then the public slug. This lets a public slug avoid dots
  while llama.cpp keeps its dotted `--alias`. Responses are rewritten to the
  requested public model id. Status: Implemented.
- **D146. The router refreshes the snapshot in the background and fails
  closed on staleness.** Defaults: 10 s refresh, 3 s fetch timeout, 60 s max
  age, 5 s worker cooldown, 2 attempts. A failed refresh keeps the
  last-known-good snapshot until max age; after that, selection fails with 503.
  An authoritative empty snapshot removes routes immediately. Status:
  Implemented.
- **D147. Selection is version-aware and load-balances per version.** A bare
  model id selects the highest ready version; `model@version` pins a version.
  Workers for the selected version are tried round-robin with in-flight lease
  accounting. Failed workers cool down, and retries exclude workers already
  attempted in this request. Status: Implemented.
- **D148. Retries happen only before response commitment.** Timeout, transport
  failure, and upstream 502/503/504 may fail over to another worker up to the
  attempt limit. A 4xx is returned without retry, and no retry occurs once a
  streaming response has started. Status: Implemented.
- **D149. Usage attribution uses the lease that produced the final response.**
  A successful or terminal upstream error records that deployment's
  `deployment_id` and `model_version_id`; a routing failure leaves both NULL
  rather than inventing attribution. Status: Implemented.
- **D150. `/v1/models` advertises both the bare model id and ready versioned
  aliases** (`model@1.0.0`), and the router accepts either. Status:
  Implemented.
- **D151. Routing metrics use bounded vocabularies, never deployment ids.**
  Labels are selection outcome, upstream attempt result, and snapshot refresh
  outcome. Eligibility, snapshot age/generation time, cooldown count, and
  retries are gauges/counters without high-cardinality labels. Status:
  Implemented.

- **D152. CI runs lint and tests for every push and pull request.** A `lint`
  job enforces `ruff check` and `ruff format --check` across `apps/api` and
  `apps/router`; a `test` job syncs the full uv workspace with all extras and
  runs both pytest suites. Superseded runs on the same ref are cancelled.
  Status: Implemented locally; first remote run lands with M11 push.
- **D153. CI tests use a PostgreSQL service for environment-bound API tests
  and Testcontainers for isolated schema/migration tests.** The service is
  migrated with Alembic before pytest; Testcontainers starts its own
  `postgres:16` so schema tests do not share state. Status: Implemented.
- **D154. CI and local commands are the same.** The workflow uses `uv sync
  --all-packages --all-extras --frozen`, `uv run`, and the same pytest
  invocations exposed by `make test` / `make lint` / `make format`. Status:
  Implemented.
- **D155. Ruff ignores are limited to framework and boundary patterns**:
  FastAPI `Depends` defaults, broad catches at HTTP/DB boundaries, blind
  exception assertions in failure-path tests, and unused `noqa` for
  side-effect imports. Everything else is enforced, including import order and
  formatting. Status: Implemented.

- **D156. M12 is the first P1 slice: OpenAI-compatible embeddings.** The
  router serves `POST /v1/embeddings` through the same snapshot, auth,
  accounting, retry, and failover path as chat. Status: Implemented.
- **D157. Deployments declare capabilities in `runtime_config.capabilities`.**
  Values are `chat` and/or `embeddings`; a deployment without the key is
  chat-only for backward compatibility. Empty or unknown lists are rejected
  at creation and omitted defensively from the snapshot. The router selects
  only deployments that support the requested operation. Status: Implemented.
- **D158. `embedding` is a registry model type, but capability is deployment
  state, not inferred from model type.** A model can be served for chat and
  embeddings when its worker supports both. Status: Implemented.
- **D159. Embeddings requests are validated and bounded before routing.**
  `input` must be a non-empty string or array of at most 2048 items; streaming
  is rejected with 400. The body is forwarded verbatim apart from the upstream
  model alias. Failover and cooldown match chat. Status: Implemented.
- **D160. Embedding usage counts prompt tokens and zero completion tokens.**
  llama.cpp reports prompt/total only; the router records completion=0 so the
  existing `total = prompt + completion` invariant holds without a schema
  migration. Missing or inconsistent usage is recorded as unavailable.
  Status: Implemented.
- **D161. Inference metrics carry a bounded `operation` label** (`chat` or
  `embeddings`) on request and duration series. No model or deployment label
  is added. Status: Implemented.
- **D162. The demo worker enables `--embeddings --pooling mean`.** Qwen2.5
  instruct embeddings validate the technical path, not similarity quality;
  production embedding traffic should use a model trained for retrieval.
  Status: Implemented for local development.

- **D163. Sluice is a universal AI infrastructure platform.** The public
  contract is "Any model. Any runtime. Anywhere."; OpenAI compatibility is one
  protocol surface, not the product boundary. Status: Accepted.
- **D164. Models and versions carry extensible contracts.** Models have a
  task and JSON metadata; versions have artifact format, optional SHA-256,
  size, and JSON metadata. Defaults are derived conservatively, never guessed
  as universal compatibility. Status: Implemented (M13).
- **D165. Model categories are broad and stable; architecture metadata is
  extensible.** Model types cover LLM/SLM, embedding, reranking, vision,
  speech, multimodal, traditional ML, and custom categories. Architecture,
  tokenizer, precision, license, and provenance live in metadata rather than
  new columns for every architecture. Status: Implemented.
- **D166. Runtime capabilities are explicit declarations exposed by the API.**
  Adapters declare tasks, artifact formats, protocols, and verified hardware;
  deployment validation and `GET /v1/runtimes` use the same declaration.
  Status: Implemented.
- **D167. Compatibility failures are 422 before a deployment row is written.**
  Unsupported task/format/protocol combinations fail fast; unknown artifact
  formats are stored but not deployable until a runtime claims them. Status:
  Implemented.
- **D168. Artifact checksums are optional but normalized.** A provided value
  becomes `sha256:<64 hex>`; no checksum is fabricated when absent. Status:
  Implemented.
- **D169. Runtime support is staged and honest.** A runtime is Available only
  after an adapter and conformance tests; candidate names are Planned, not
  support claims. GPU hardware is declared only after GPU verification.
  Status: Implemented as a rule.
- **D170. Control plane, data plane, and providers are separate contracts.**
  Provider lifecycle never defines inference semantics; the router has no
  synchronous database dependency. Status: Accepted; provider interfaces land
  in M20+.

- **D171. Artifacts use a provider-independent storage contract.** S3 is the
  production backend; a local deterministic backend is used for tests. GCS and
  Azure can implement the same interface later. Status: Implemented (M14).
- **D172. Uploads go directly to object storage via short-lived presigned
  URLs.** FastAPI never buffers model bytes. Single PUT and multipart sessions
  are supported. Status: Implemented.
- **D173. Managed artifacts become deployable only after SHA-256 and size
  verification.** S3 ETags are never accepted as content checksums. Status:
  Implemented.
- **D174. Artifacts and upload sessions have explicit durable states.**
  Pending, uploading, verifying, ready, failed, and deleting; sessions can be
  active, completed, expired, or aborted. Interrupted verification fails closed
  on control-plane restart. Status: Implemented.
- **D175. Multi-file bundles use a path-based manifest.** Paths are relative,
  unique, normalized, and traversal-safe; every file has its own checksum and
  object key. Status: Implemented for storage; runtime bundle execution is not
  implemented.
- **D176. Managed artifacts link to immutable model versions by `artifact_id`.**
  External URI versions remain supported with `artifact_id = NULL`. Versions
  cannot reference artifacts that are not ready. Status: Implemented.
- **D177. Referenced artifacts cannot be deleted.** Service checks return 409
  and a RESTRICT foreign key backs the rule. Status: Implemented.
- **D178. Quota reservation is serialized in PostgreSQL.** Active-session and
  storage-byte limits are checked under an advisory lock before rows are
  written. Status: Implemented.
- **D179. Upload verification and cleanup are bounded and observable.**
  Concurrency, size, part count, session lifetime, and verification timeout are
  configurable; metrics use bounded operation/outcome labels. Status:
  Implemented.
- **D180. MinIO's open-source server is archived and no longer distributable.**
  Local development and tests use SeaweedFS through the S3 API; the S3 backend
  remains the production contract. Status: Implemented as an environment
  adaptation.
- **D181. AWS S3 production compatibility remains unverified.** No paid AWS
  resources or credentials are used during development. Status: Explicitly
  unverified.
- **D182. Worker artifact caching is checksum-keyed, atomic, deduplicated, and
  bounded.** A cache foundation verifies bytes before atomic rename, shares one
  in-flight download per digest, and evicts least-recently-used files to a byte
  limit. Runtime integration is deferred until a runtime loads artifacts.
  Status: Implemented as a foundation.
- **D183. Deployment lifecycle paths must release row locks before returning or
  propagating errors.** Early in-progress returns and exception paths now roll
  back explicitly; leaving the transaction open deadlocked concurrent starts
  and was the root cause of the CI suite hang. Status: Implemented.

- **D184. Dashboard service integration is server-proxied with direct presigned
  artifact transfer.** Control-plane, router, and Prometheus URLs are server-only
  environment variables; browser traffic uses same-origin route handlers. Model
  bytes never traverse Next.js. SSE is passed through without buffering.
  Status: Implemented.
- **D185. Only backend-backed capabilities are interactive.** Planned modules
  publish their required API contracts and are visibly marked. No client-side
  fake RAG, agent, training, evaluation, log, or trace state is permitted.
  Status: Implemented.
- **D186. Playground targets come from the authenticated routing snapshot.**
  The dashboard server reads READY chat deployments with the internal token and
  returns a sanitized target list. This avoids enumerating every model's
  versions in the browser and reflects the router's actual ready set.
  Status: Implemented.

## 18. Deferred and open decisions

| # | Question | Current stance | Needed before |
|---|---|---|---|
| O1 | UUID vs integer public IDs | Integer PKs; no public UUID | Any external API that exposes IDs |
| O2 | DB CHECK constraints vs service validation for `model_type` / `runtime` | Service validation implemented; DB stays plain strings | Adding a DB-level guard if drift appears |
| O3 | Can a version be registered before its artifact exists? | Resolved: `artifact_uri` required and non-blank | Upload workflows may revisit |
| O4 | Does deleting a model with deployments cascade or get blocked? | Resolved: deletion is blocked by service check and FK RESTRICT (409) | — |
| O5 | One model per router vs registry-driven routing | Resolved: registry/deployment snapshot drives routing (D142–D151) | — |
| O6 | `llama.cpp` image tag pinning | `:server` moves; pin during spike | Committing the llama image |
| O7 | CPU throughput / demo model final choice | Qwen2.5-0.5B Q4_K_M proposed | M4a spike |
| O8 | Retry/backpressure policy | Not in M4a | P1 router work |
| O9 | Streaming cancellation semantics | Generator `finally` closes upstream; no explicit cancel endpoint | P2 cancellation work |
| O10 | Cost rates per model | Not modeled; usage tokens are available | Usage/billing |
| O11 | Usage retention and rollups | Rows kept indefinitely in M8 | Billing/ops retention policy |

## 19. Commit trail (context for the log)

- `49d8657` monorepo scaffold.
- `8aa5d1b`–`7963017` API foundation: config, sync/async DB, sessions,
  `system_metadata` model.
- `d5c51de` metadata CRUD, Alembic, model registry schema, 42 tests passing.
- `79a4385` M4a: router, llama.cpp compose stack, contract tests; end-to-end
  generation verified on CPU.
- API keys + router auth implemented; API suite 48 passing.
- M6 registry CRUD implemented; API suite 65 passing, router 11 passing.
- M7 deployment lifecycle implemented; API suite 113 passing, real llama.cpp
  worker start/stop/health-failure verified.
- M8 usage accounting implemented; API suite 129 passing, router 43 passing,
  real streaming/non-streaming usage captured and interrupted streams marked
  incomplete.
- M9 observability implemented; API suite 137 passing, router 58 passing,
  Prometheus scraping all targets, Grafana dashboard backed by live data.
- M10 registry-driven routing implemented; API suite 143 passing, router 76
  passing, two real llama.cpp workers round-robin and fail over, deployment
  removal propagates through the snapshot.
- M11 CI enforcement implemented; GitHub Actions lint + test jobs, service
  PostgreSQL migration, Testcontainers suites, and Makefile targets.
- M12 embeddings implemented; API suite 145 passing, router 82 passing, live
  embeddings and chat served by one worker, capability rejection verified.
- M13 universal model contracts implemented; API suite 148 passing, router 82
  passing, migration backfills verified, runtime catalogue and 422
  compatibility enforcement verified against the live control plane.
- M14 artifact management implemented; API suite 165 passing, router 82
  passing, 469 MiB GGUF uploaded/verified through a real S3-compatible backend,
  referenced-deletion and checksum-mismatch paths verified, concurrent
  deployment deadlock fixed.
- M15 managed runtime materialization implemented; API suite 177 passing,
  router 82 passing, worker 9 passing, and a 469 MiB uploaded GGUF served
  chat streaming/non-streaming through the router from a managed worker cache.

## 21. Managed workers and uploaded artifacts (M15)

- **D187. Managed model execution runs in a separate worker agent, not the API.**
  The control plane stores metadata and authorizes downloads; the worker
  downloads, verifies, materializes, and supervises one runtime process.
  Status: Implemented.
- **D188. Worker downloads use an internal signed URL.** `S3ArtifactStore`
  signs through its private endpoint for the authenticated
  `/v1/artifacts/{id}/worker-download` manifest, while public downloads keep
  the public endpoint. This avoids Docker-internal hostnames in browsers and
  localhost URLs inside workers. Status: Implemented.
- **D189. Worker cache keys combine artifact id and manifest digest.** Files
  are verified before an atomic rename, interrupted temp directories are
  removed on startup, and concurrent requests dedupe with a per-key lock.
  Status: Implemented.
- **D190. Deployment leases protect cached artifacts.** A lease is held while
  a runtime is active; stop releases it and unleased LRU entries can be evicted
  to honor optional cache limits. Minimum free disk headroom is enforced before
  download. Status: Implemented.
- **D191. One active managed deployment per worker endpoint.** A conflicting
  start returns 409 rather than silently replacing a serving process. Scaling
  requires more worker agents. Status: Implemented.
- **D192. Managed runtime configuration is allowlisted on both planes.**
  Unknown keys (including `trust_remote_code` and command-like overrides) are
  rejected; model files, URLs, and internal metadata are injected by the
  control plane and revalidated by the worker. Status: Implemented.
- **D193. vLLM is contract-complete but not claimed live-verified.** The
  adapter and worker support allowlisted vLLM launch flags and report a missing
  GPU/binary honestly. Live verification requires CUDA hardware and the vLLM
  binary. Status: Accepted (verification blocked by environment).
