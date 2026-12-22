# Metric reference

All durations are seconds. Labels are deliberately bounded; request ids, key
ids, raw URLs, endpoints, exception text, and user input are never labels.

## Router — `sluice_router.*` (producer: `apps/router`)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_router_http_requests_total` | counter | requests | `method`, `route`, `status` | Every HTTP request that reached the router, including 401/404. |
| `sluice_router_http_request_duration_seconds` | histogram | s | `method`, `route` | Duration through response completion, including full SSE streams. |
| `sluice_router_http_requests_in_flight` | gauge | requests | — | Requests currently being served. |
| `sluice_router_upstream_requests_total` | counter | requests | `endpoint` | Calls to the inference upstream. |
| `sluice_router_upstream_request_duration_seconds` | histogram | s | `endpoint` | Upstream call duration. |
| `sluice_router_upstream_errors_total` | counter | errors | `endpoint`, `reason` | Upstream failures (`transport`, `http_status`, `stream`, `internal`). |
| `sluice_router_upstream_timeouts_total` | counter | timeouts | `endpoint` | Upstream calls that timed out. |

## Inference — `sluice_inference.*` (producer: router)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_inference_requests_total` | counter | requests | `streaming`, `outcome`, `operation` | Completed inference attempts by outcome and operation (`chat`, `embeddings`). |
| `sluice_inference_request_duration_seconds` | histogram | s | `streaming`, `operation` | Inference duration through completion. |
| `sluice_inference_time_to_first_token_seconds` | histogram | s | — | From inference start to the first non-empty generated content event. Excludes role-only, empty-delta, and usage-only SSE events. Includes request handling, queueing, and upstream connection time. Never observed for non-streaming responses. |
| `sluice_inference_prompt_tokens_total` | counter | tokens | — | Authoritative prompt tokens from the runtime. |
| `sluice_inference_completion_tokens_total` | counter | tokens | — | Authoritative completion tokens from the runtime; embeddings contribute zero. |
| `sluice_inference_generated_tokens_per_second` | histogram | tokens/s | — | Per-request `completion_tokens / (duration − TTFT)`; without TTFT, the full request duration is the denominator. Only observed when authoritative usage exists. |
| `sluice_inference_requests_in_flight` | gauge | requests | — | Inference requests currently being served. |
| `sluice_inference_stream_interruptions_total` | counter | streams | — | Streams ended by client disconnect or cancellation. |
| `sluice_inference_usage_unavailable_total` | counter | responses | `status` | Responses without authoritative usage (`unavailable` or `incomplete`). Such responses never increment token counters. |

Inter-token latency is not exposed: SSE chunks do not map one-to-one to
tokens, so a chunk-latency metric would be mislabelled if called inter-token.

## Accounting delivery — `sluice_accounting.*` (producer: router)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_accounting_events_created_total` | counter | events | — | Usage events built per inference request. |
| `sluice_accounting_events_enqueued_total` | counter | events | — | Events accepted into the bounded queue. |
| `sluice_accounting_events_delivered_total` | counter | events | `result` | Events accepted by the control plane (`persisted` or `duplicate`). |
| `sluice_accounting_delivery_attempts_total` | counter | attempts | — | HTTP delivery attempts, including retries. |
| `sluice_accounting_retries_total` | counter | retries | — | Retried attempts. |
| `sluice_accounting_events_dropped_total` | counter | events | `reason` | Events never delivered (`queue_overflow`, `retry_exhausted`, `shutdown_timeout`). |
| `sluice_accounting_delivery_failures_total` | counter | failures | `reason` | Delivery failures (`queue_overflow`, `conflict`, `rejected`, `retry_exhausted`, `shutdown_timeout`). |
| `sluice_accounting_queue_depth` | gauge | events | — | Events waiting for delivery; excludes the event currently being delivered. |
| `sluice_accounting_queue_capacity` | gauge | events | — | Configured queue size (default 1000; 0 when delivery is disabled). |
| `sluice_accounting_delivery_duration_seconds` | histogram | s | — | One HTTP delivery attempt. |

Delivery is best-effort with bounded retries and idempotent persistence; a
router crash can lose queued events (ADR-0003). `delivery_attempts` counts
attempts, not unique events.

## Routing — `sluice_routing.*` (producer: router)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_routing_requests_total` | counter | requests | `outcome` | Logical inference requests by initial routing result (`selected`, `unknown_model`, `model_unavailable`, `no_worker`, `stale_snapshot`). |
| `sluice_routing_selection_failures_total` | counter | requests | `reason` | Requests that could not get a worker lease. |
| `sluice_routing_upstream_attempts_total` | counter | attempts | `result` | Every upstream attempt (`success`, `http_error`, `timeout`, `transport`, `retryable_status`, `internal`). |
| `sluice_routing_retries_total` | counter | retries | — | Additional upstream attempts after a retryable failure. |
| `sluice_routing_snapshot_refresh_total` | counter | refreshes | `outcome` | Snapshot refresh attempts (`success`, `fetch_error`, `auth_error`, `malformed`, `error`). |
| `sluice_routing_snapshot_refresh_duration_seconds` | histogram | s | — | Snapshot fetch and parse duration. |
| `sluice_routing_snapshot_age_seconds` | gauge | s | — | Age of the current snapshot. |
| `sluice_routing_snapshot_generated_timestamp_seconds` | gauge | unix s | — | Control-plane generation time of the current snapshot. |
| `sluice_routing_eligible_deployments` | gauge | deployments | — | Deployments eligible for routing in the current snapshot. |
| `sluice_routing_cooldown_workers` | gauge | workers | — | Workers currently in routing cooldown. |

Deployment ids and model names are never labels. `routing_requests_total`
counts logical requests once; `upstream_attempts_total` counts network
attempts and can exceed it after failover.

## Artifacts — `sluice_artifact.*` (producer: API)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_artifact_upload_attempts_total` | counter | sessions | `operation` | Upload sessions requested. |
| `sluice_artifact_uploads_succeeded_total` | counter | uploads | `operation` | Uploads completed and verified. |
| `sluice_artifact_upload_failures_total` | counter | uploads | `reason` | Failures (`verification`, `aborted`, `expired`). |
| `sluice_artifact_bytes_uploaded_total` | counter | bytes | `backend` | Verified artifact bytes. |
| `sluice_artifact_verification_duration_seconds` | histogram | s | — | Completion plus integrity verification duration. |
| `sluice_artifact_storage_operations_total` | counter | operations | `operation`, `outcome` | Storage calls (`presign_put`, `presign_get`, `create_multipart`, `complete_multipart`, `verify`, `delete`). |
| `sluice_artifact_storage_operation_duration_seconds` | histogram | s | `operation` | Storage call duration. |
| `sluice_artifact_quota_rejections_total` | counter | requests | `reason` | Rejected by `artifact_size`, `active_uploads`, or `storage_quota`. |
| `sluice_artifact_deleted_total` | counter | artifacts | `kind` | Deleted artifacts (`single`, `bundle`). |

Artifact ids, object keys, model ids, and presigned URLs never become labels.

## Control plane HTTP — `sluice_api.*` (producer: `apps/api`)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_api_http_requests_total` | counter | requests | `method`, `route`, `status` | All API requests, with full route templates (`/v1/models/{slug}`). |
| `sluice_api_http_request_duration_seconds` | histogram | s | `method`, `route` | Request duration. |
| `sluice_api_http_requests_in_flight` | gauge | requests | — | Requests currently being served. |
| `sluice_api_errors_total` | counter | errors | `type` | `client` (4xx), `server` (5xx HTTP errors), `validation`, `unhandled`. |
| `sluice_api_database_operation_duration_seconds` | histogram | s | `operation` | Explicitly instrumented DB work (`health_check`, `usage_ingest`); no SQLAlchemy-wide hook. |
| `sluice_api_database_errors_total` | counter | errors | `operation` | Failures of those operations. |

## Usage ingestion — `sluice_usage.*` (producer: API)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_usage_events_received_total` | counter | events | — | Events that reached the ingestion handler. |
| `sluice_usage_events_persisted_total` | counter | events | — | Events committed to the ledger. |
| `sluice_usage_events_duplicate_total` | counter | events | — | Identical retries acknowledged. |
| `sluice_usage_events_conflict_total` | counter | events | — | Conflicting retries rejected with 409. |
| `sluice_usage_events_rejected_total` | counter | events | `reason` | Rejected before persistence (`validation`, `unauthorized`, `disabled`). |
| `sluice_usage_ingestion_duration_seconds` | histogram | s | — | Ingestion handler duration. |
| `sluice_usage_persistence_errors_total` | counter | errors | — | Unexpected failures while persisting. |

## Deployments — `sluice_deployment.*` (producer: API)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `sluice_deployment_operations_total` | counter | operations | `operation`, `outcome` | create/status/start/stop/delete and success/error. |
| `sluice_deployment_operation_duration_seconds` | histogram | s | `operation` | Operation duration. |
| `sluice_deployment_state_transitions_total` | counter | transitions | `from_state`, `to_state` | Observed transitions, including `none → pending` on creation. Restart recovery is not split by prior state. |
| `sluice_deployment_health_checks_total` | counter | probes | `runtime`, `outcome` | Worker health probes (`healthy`/`unhealthy`). |
| `sluice_deployment_health_check_duration_seconds` | histogram | s | `runtime` | Probe duration. |
| `sluice_deployment_health_check_failures_total` | counter | probes | `runtime` | Probes that did not report healthy. |

No deployment-count or per-state gauge is exposed: it would go stale after a
restart and race concurrent transitions.

## llama.cpp (producer: `llama-server --metrics`)

The runtime exposes its own `llamacpp:*` series (tokens, cache, request
counters). They describe the worker process, not Sluice's routing or
accounting, and are scraped as the `llama-server` job.

## Cardinality

Labels are closed sets: HTTP methods, route templates, status codes, streaming
flags, outcomes, reasons, runtimes, and state names. Series counts observed in
the local stack are roughly 190 (router) and 90 (API); routing adds a fixed
set of outcome/result labels, not per-deployment series.
