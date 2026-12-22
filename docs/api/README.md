# API reference

The control-plane API is served by `apps/api` on port `8000`. All routes are
prefixed with `/v1`. Errors use the envelope
`{"error": {"code", "message", "request_id"}}`.

Implemented surfaces:

- **Health** — `GET /v1/health`, `GET /v1/health/ready`.
- **API keys** — create, list, and soft-revoke keys; verify a key for the
  router (`POST /v1/auth/verify`).
- **Model registry** — models and immutable versions, documented below.
- **Metadata** — internal key/value CRUD, kept as a layering proof (D48).

Deployments, usage, and metrics endpoints are planned (see `ROADMAP.md`).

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
  "runtime": "sklearn",
  "artifact_uri": "s3://sluice-models/fraud/1.0.0/",
  "runtime_config": {"n_estimators": 100}
}
```

Validation: `model_type` ∈ {`traditional_ml`, `llm`}, `runtime` ∈ {`sklearn`,
`vllm`}, `artifact_uri` required (≤2048 chars), version ≤64 chars matching
`[A-Za-z0-9][A-Za-z0-9._-]*`. Versions are immutable; register a new one to
change an artifact.
