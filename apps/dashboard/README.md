# Sluice Dashboard

The operator console for Sluice. Next.js App Router, React 19, strict
TypeScript, Tailwind, shadcn/ui-style Radix primitives, and TanStack Query.

## What is real

Everything interactive is backed by an implemented API:

- Infrastructure overview from registry, deployment, artifact, and usage APIs.
- Model registration, immutable version creation, and deletion.
- Verified artifact uploads with local SHA-256 streaming, presigned single and
  multipart PUTs, server verification, download authorization, and deletion.
- Deployment creation, start/stop/delete, live worker probes, integration
  snippets, and per-deployment usage.
- Streaming OpenAI-compatible chat with TTFT, server usage, finish reason,
  cancellation, regeneration, Markdown, and request inspection.
- Usage analytics, allowlisted Prometheus metrics, API key lifecycle, settings,
  and searchable documentation.
- Command palette, keyboard navigation, dark/light/system themes, and
  responsive navigation.

RAG Studio, Agent Studio, Fine-tuning, Evaluations, Logs, and Traces are marked
planned. Each page documents the backend contract required before it can be
implemented; none exposes fake data or actions.

## Local development

Prerequisites: Node 20+, pnpm 10, and a running Sluice control plane/router.

```bash
cd /path/to/Sluice
pnpm install
cp apps/dashboard/.env.example apps/dashboard/.env.local
pnpm --filter @sluice/dashboard dev
```

Open http://127.0.0.1:3100.

Default service URLs:

```dotenv
SLUICE_CONTROL_PLANE_URL=http://localhost:8000
SLUICE_ROUTER_URL=http://localhost:8001
SLUICE_PROMETHEUS_URL=http://localhost:9090
SLUICE_GRAFANA_URL=http://localhost:3000
NEXT_PUBLIC_ROUTER_PUBLIC_URL=http://localhost:8001
```

`SLUICE_*` URLs are server-only. Only `NEXT_PUBLIC_ROUTER_PUBLIC_URL` appears in
client-rendered integration snippets, and `NEXT_PUBLIC_ARTIFACT_QUOTA_BYTES` is
display-only. Keep the configured multipart threshold/part size aligned with
the API if you change backend defaults.

Run the full Compose console with:

```bash
docker compose up -d --build dashboard
```

## Quality commands

```bash
pnpm --filter @sluice/dashboard lint
pnpm --filter @sluice/dashboard typecheck
pnpm --filter @sluice/dashboard test
pnpm --filter @sluice/dashboard build
pnpm --filter @sluice/dashboard test:e2e
```

Current results: 17 unit/component tests, 9 browser E2E tests, clean lint and
types, and a passing production build. Playwright E2E expects the local Sluice
stack and a ready llama.cpp deployment. It creates and cleans up temporary
models/artifacts and revokes its test key. Deployment lifecycle state
transitions use deterministic API fixtures because worker health probes are
environment-dependent; streaming inference, registry mutations, uploads, and
key lifecycle run against the real backend.
Set `PLAYWRIGHT_BASE_URL` to test an existing deployment. On hosts where
Chromium is installed outside Playwright's cache, set
`PLAYWRIGHT_CHROMIUM_EXECUTABLE`.

## Visual review

| Overview | Playground |
|---|---|
| ![Overview](docs/assets/dashboard/overview.png) | ![Playground](docs/assets/dashboard/playground.png) |

| Models | Artifacts |
|---|---|
| ![Models](docs/assets/dashboard/models.png) | ![Artifacts](docs/assets/dashboard/artifacts.png) |

| Deployments | Deployment detail |
|---|---|
| ![Deployments](docs/assets/dashboard/deployments.png) | ![Deployment detail](docs/assets/dashboard/deployment-detail.png) |

| Analytics | Metrics |
|---|---|
| ![Analytics](docs/assets/dashboard/analytics.png) | ![Metrics](docs/assets/dashboard/metrics.png) |

| Light theme | Mobile |
|---|---|
| ![Light theme](docs/assets/dashboard/overview-light.png) | ![Mobile](docs/assets/dashboard/overview-mobile.png) |

## Architecture

- `app/api/control/[...path]`: server-side control-plane proxy.
- `app/api/router/[...path]`: streaming-safe router proxy.
- `app/api/observability/metrics`: allowlisted PromQL queries.
- `app/api/dashboard/catalog`: cached registry/version aggregation.
- `lib/api`: typed client, query hooks, normalized errors.
- `lib/upload.ts`: chunked SHA-256 and direct object-storage transfer.
- `lib/sse.ts`: incremental SSE parser.
- `components/ui`: accessible Radix-based primitives.
- `components/shared`: console states, status, copy, Monaco JSON viewer.

The dashboard never deserializes model artifacts and never proxies artifact
bytes. Presigned URLs are treated as short-lived bearer credentials.

## Measured performance

Production build (Next.js 15.5.7):

| Route | Route JS | First-load JS |
|---|---:|---:|
| Overview | 8.82 kB | 177 kB |
| Models | 7.5 kB | 226 kB |
| Artifacts | 10.4 kB | 202 kB |
| Deployments | 6.64 kB | 215 kB |
| Playground | 108 kB | 286 kB |

Lighthouse against the production server on this host:

| Profile | Performance | Accessibility | Best practices | LCP | CLS |
|---|---:|---:|---:|---:|---:|
| Desktop | 90 | 100 | 100 | 0.7 s | 0.005 |
| Mobile (throttled) | 69 | 100 | 96 | 3.2 s | 0 |

Charts and Monaco are lazy-loaded. The Overview first-load bundle dropped from
319 kB to 177 kB after splitting charting code. Mobile TBT remains the main
performance constraint under Lighthouse throttling.

## Known limitations

- No dashboard authentication or RBAC; the current control plane is a trusted
  operator surface.
- No worker hardware telemetry API (CPU/GPU/VRAM are unavailable, not zero).
- No alert, structured log, or trace query API. Grafana links are provided.
- Analytics buckets at most 500 usage records client-side; it is not a
  replacement for long-term Prometheus storage.
- Bundle artifacts can be uploaded but llama.cpp cannot execute bundles.
- AWS S3 has not been live-verified; local tests use SeaweedFS.

## Demo walkthrough

1. Open **Artifacts**, upload a GGUF, and watch hash/upload/verify transitions.
2. Open **Models**, register a model and a version backed by that artifact.
3. Open **Deployments**, create a deployment for the version, start it, and
   inspect the live worker probe and integration snippets.
4. Open **API Keys**, create a key, and copy the one-time secret.
5. Open **Playground**, paste the key, stream a response, cancel a generation,
   and inspect TTFT vs server-reported token usage.
6. Open **Analytics** and **Metrics** to show usage accounting and Prometheus
   signals. Finish in **Docs** for the API capability matrix.
