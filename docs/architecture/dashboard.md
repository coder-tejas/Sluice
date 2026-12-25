# Dashboard architecture

Status: implemented in M14.5 as `apps/dashboard`.

## Runtime shape

The dashboard is a Next.js App Router application deployed as a standalone Node
server on port 3100. It is an operator console, not part of the inference data
path.

```mermaid
flowchart LR
    Browser --> Dashboard
    Dashboard -->|/api/control/*| API[Control plane]
    Dashboard -->|/api/router/*| Router[Inference router]
    Dashboard -->|/api/observability/metrics| Prometheus
    Dashboard -->|presigned PUT/GET| S3[(S3-compatible storage)]
```

Service URLs are server-only environment variables. Same-origin route handlers
proxy the control plane and router, which avoids browser CORS configuration and
keeps internal endpoints out of client bundles. The router proxy passes the
response stream through without buffering so SSE tokens arrive incrementally.

Artifact bytes never pass through Next.js. The browser hashes files in chunks
with `hash-wasm`, requests a presigned upload session, PUTs directly to object
storage with progress tracking, then asks the control plane to verify. Multipart
uploads use signed part URLs and require the bucket CORS policy to expose ETags.

## State ownership

- TanStack Query: all server state, polling, caching, invalidation.
- Zustand: sidebar collapse and command palette UI state only.
- React Hook Form + Zod: create/edit forms and JSON validation.
- `sessionStorage`: the optional playground router key for the current tab only.
- No API key or presigned URL is written to `localStorage` or application logs.

OpenAPI-generated types in `@Sluice/types` define the backend contract. The
shared client normalizes the control-plane error envelope into `ApiError`.

## Explicit non-capabilities

The backend has no tenant authentication, worker hardware telemetry, alert
query API, structured log query, trace query, RAG pipeline, agent runtime,
fine-tuning job service, or evaluation service. The UI exposes those boundaries
instead of fabricating state.

## Performance

Heavy chart modules, Markdown rendering, and Monaco load only on routes that use
them. The production build reports route-level chunks; see the dashboard README
for measured bundle output. The Playground parses SSE incrementally and stops
reading when the user cancels.

## Decisions

- **D184:** Dashboard proxies service APIs server-side and uses direct presigned
  artifact transfers instead of proxying model bytes.
- **D185:** Only implemented backend capabilities are interactive. Planned
  modules publish their required contracts and remain visibly marked.
