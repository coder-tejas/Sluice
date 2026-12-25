# API reference

The control-plane API is served by `apps/api` on port `8000`. All routes are
prefixed with `/v1`. Errors use the envelope
`{"error": {"code", "message", "request_id"}}`.

Implemented surfaces:

- **Health** — `GET /v1/health`, `GET /v1/health/ready`.
- **API keys** — create, list, and soft-revoke keys; verify a key for the
  router (`POST /v1/auth/verify`).
- **Model registry** — models and immutable versions, documented below.
- **Deployments** — attach a registered version to a llama.cpp worker and
  manage its lifecycle, documented below.
- **Metadata** — internal key/value CRUD, kept as a layering proof (D48).
- **Runtimes** — `GET /v1/runtimes` capability catalogue, including
  `llama_cpp_external`, `llama_cpp_managed`, and `vllm`, streaming/batch flags,
  and runtime config schemas.
- **Artifacts** — presigned upload sessions, verification, download
  authorization, listing, deletion.
- **Usage and metrics** — usage ingestion/query and Prometheus exposition.

Artifact endpoints are a trusted-operator surface in the current single-tenant
deployment; project authorization is planned with M39.

## Model registry

| Method | Path | Notes |
|---|---|---|
| POST | `/v1/models` | 201; `slug` derived from `name` when omitted |
| GET | `/v1/models` | `limit` (1–500), `offset` |
| GET | `/v1/models/{slug}` | 404 when absent |
| PATCH | `/v1/models/{slug}` | `name` and/or `description` only |
| DELETE | `/v1/models/{slug}` | 204; cascades versions |
| POST | `/v1/models/{slug}/versions` | 201; 409 on duplicate version |
| GET | `/v1/models/{slug}/versions` | `limit`, `offset` |
| GET | `/v1/models/{slug}/versions/{version}` | 404 when absent |
| DELETE | `/v1/models/{slug}/versions/{version}` | 204 |

Request bodies:

```json
{
  "name": "Fraud Detector",
  "slug": "fraud-detector",
  "description": "Scores card transactions",
  "model_type": "traditional_ml"
}
```

```json
{
  "version": "1.0.0",
  "runtime": "vllm",
  "artifact_id": 42,
  "runtime_config": {"n_estimators": 100}
}
```

Exactly one of `artifact_id` (verified managed artifact) or `artifact_uri`
(external, unverified URI) is required. Managed versions inherit artifact
format, checksum, and size and use `artifact://<id>` as their URI. Versions are
immutable; register a new one to change an artifact. Model categories are
extensible and `task` defaults from `model_type`.

## Artifacts

| Method | Path | Notes |
|---|---|---|
| POST | `/v1/artifacts/uploads` | 201; creates scoped single/multipart upload URLs |
| POST | `/v1/artifacts/uploads/{id}/complete` | Idempotent; verifies SHA-256 and size |
| DELETE | `/v1/artifacts/uploads/{id}` | Aborts an active session |
| GET | `/v1/artifacts` | `limit`, `offset`, `status`, `kind`, `artifact_format` |
| GET | `/v1/artifacts/{id}` | Metadata and manifest |
| GET | `/v1/artifacts/{id}/download` | Short-lived signed URLs; no permanent URL |
| GET | `/v1/artifacts/{id}/worker-download` | Internal-auth manifest with private-endpoint signed URLs for managed workers |
| DELETE | `/v1/artifacts/{id}` | 204; 409 if referenced by a version |

Single-file create body:

```json
{
  "name": "model.gguf",
  "artifact_format": "gguf",
  "size_bytes": 491400032,
  "sha256": "74a4...a9db"
}
```

Bundles provide `files: [{path, size_bytes, sha256}]` and omit top-level size
and checksum. Completion fails if stored bytes do not match. See
`docs/architecture/artifacts.md`.

## Deployments

| Method | Path | Notes |
|---|---|---|
| POST | `/v1/deployments` | 201; unique `name`, version must exist, endpoint must be http(s) |
| GET | `/v1/deployments` | `limit`, `offset`, `model_version_id`, `observed_state` filters |
| GET | `/v1/deployments/{id}` | Persisted state (last observation) |
| GET | `/v1/deployments/{id}/status` | Live worker probe; reconciles READY→FAILED if the worker is down |
| POST | `/v1/deployments/{id}/start` | 200 ready, 202 already starting, 502 worker unhealthy, 409 invalid |
| POST | `/v1/deployments/{id}/stop` | 200 stopped, 202 already stopping, 409 invalid |
| DELETE | `/v1/deployments/{id}` | 204; blocked while ready/starting/stopping |

Create body:

```json
{
  "name": "fraud-prod",
  "model_version_id": 7,
  "runtime": "llama_cpp_external",
  "worker_endpoint": "http://llama-server:8080",
  "runtime_config": {}
}
```

Lifecycle:

- `desired_state` is operator intent (`ready` or `stopped`); `observed_state`
  is what Sluice verified (`pending`, `starting`, `ready`, `stopping`,
  `stopped`, `failed`).
- READY is reported only after `GET {worker_endpoint}/health` returns 200.
  A 503 (model still loading), timeout, or connection failure produces
  `failed` with a `failure_reason`.
- Repeated start/stop calls are idempotent; concurrent lifecycle calls return
  202 while one is in progress.
- The P0 runtime is `llama_cpp_external`: Sluice does **not** start or kill the
  worker process. Start attaches to an already-running, healthy worker and
  stop detaches Sluice's association. Deploying a model version does not yet
  route production traffic to it; router-side selection arrives with M10.

Referential integrity: deleting a model or version referenced by any
deployment returns 409. The database also enforces this with a `RESTRICT`
foreign key, so the model→version cascade cannot remove a deployed version.

## Usage

| Method | Path | Notes |
|---|---|---|
| POST | `/v1/usage/events` | Internal; requires `X-Internal-Token`; 201 new, 200 duplicate, 409 conflict |
| GET | `/v1/usage/records` | Paginated ledger with filters |
| GET | `/v1/usage/summary` | PostgreSQL aggregates over the same filters |

Ingestion body:

```json
{
  "request_id": "5f0c...",
  "requested_model": "qwen2.5-0.5b-instruct",
  "api_key_id": 3,
  "model_version_id": null,
  "deployment_id": null,
  "usage_status": "complete",
  "streaming": true,
  "outcome": "success",
  "status_code": 200,
  "prompt_tokens": 31,
  "completion_tokens": 8,
  "total_tokens": 39,
  "started_at": "2026-12-22T08:00:00Z",
  "completed_at": "2026-12-22T08:00:00.320Z",
  "duration_ms": 320
}
```

Rules:

- `usage_status` is `complete` (token counts present and consistent),
  `unavailable` (runtime returned no usage), or `incomplete` (interrupted
  stream). Non-complete rows must have NULL token counts: unknown is never 0.
- `request_id` is server-generated by the router and unique; retries are
  idempotent, conflicting payloads are rejected with 409 and do not overwrite.
- Attribution fields are optional and authoritative when present. They become
  NULL if the key, version, or deployment is later deleted; tokens remain.
- Requests rejected before inference (bad JSON, unknown model) produce no row.

Queries:

- `GET /v1/usage/records` supports `limit`, `offset`, `start`, `end`, `model`,
  `deployment_id`, `api_key_id`, `model_version_id`, `outcome`, `usage_status`.
- `start` is inclusive and `end` exclusive, both UTC.
- `GET /v1/usage/summary` returns `request_count`, `success_count`,
  `failed_count`, `streaming_count`, `complete_count`, `unavailable_count`,
  `incomplete_count`, and prompt/completion/total token sums. Sums are 0 when
  no row carries usage; `request_count` and the status counts distinguish an
  empty range from genuine zero-token requests.

Authorization: read endpoints share the management API's current trust model
(no per-user auth). `POST /v1/usage/events` is protected by the internal token.
