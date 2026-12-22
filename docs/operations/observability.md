# Observability

Sluice exposes Prometheus metrics from the API, the router, and llama.cpp.
Metric semantics, labels, and limitations are in [metrics.md](metrics.md).

## Local stack

`docker compose up -d` starts:

| Service | URL | Purpose |
|---|---|---|
| Prometheus | http://127.0.0.1:9090 | Scrapes API, router, llama.cpp, and itself |
| Grafana | http://127.0.0.1:3000 | `admin` / `admin`; Prometheus datasource and "Sluice Overview" dashboard are provisioned |

The API serves `/metrics` on port 8000 and the router on port 8001. Both are
plain HTTP endpoints on the service port; production deployments must keep
them on an internal network or behind the same restrictions as the services
themselves.

Configuration lives in code:

- `observability/prometheus/prometheus.yml` — scrape jobs (15 s interval,
  5 s timeout) and rule file mount.
- `observability/alerts/sluice-dev.rules.yml` — development alert defaults.
- `observability/grafana/provisioning/` — datasource and dashboard provider.
- `observability/grafana/dashboards/overview.json` — service overview,
  inference performance, accounting health, and control-plane panels.

llama.cpp needs `--metrics` to expose `/metrics`; Compose passes it. Without
the flag the endpoint returns 501 and the `llama-server` target is down.

## Alerts

The development rules cover router/API availability, sustained inference error
rate, dropped accounting events, accounting queue pressure, upstream timeouts,
and repeated worker health-check failures. Thresholds are development
defaults, not production SLOs; adjust windows and ratios per environment.

Validate assets before changing them:

```bash
docker run --rm --entrypoint promtool \
  -v "$PWD/observability/prometheus:/etc/prometheus" \
  -v "$PWD/observability/alerts:/etc/prometheus/rules" \
  prom/prometheus:latest check config /etc/prometheus/prometheus.yml

docker run --rm --entrypoint promtool \
  -v "$PWD/observability/alerts:/etc/prometheus/rules" \
  prom/prometheus:latest check rules /etc/prometheus/rules/sluice-dev.rules.yml
```

## Tracing

OpenTelemetry remains a P2 item (D77); this milestone adds metrics only.
