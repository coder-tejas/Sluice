import { NextResponse } from "next/server";
import { serverConfig } from "@/lib/env";

export const dynamic = "force-dynamic";

const queries: Record<string, string> = {
  requestRate: 'sum(rate(sluice_router_http_requests_total[5m]))',
  errorRate: 'sum(rate(sluice_router_http_requests_total{status=~"5.."}[5m])) / clamp_min(sum(rate(sluice_router_http_requests_total[5m])), 0.000001)',
  p95Latency: 'histogram_quantile(0.95, sum by (le) (rate(sluice_router_http_request_duration_seconds_bucket[5m])))',
  inFlight: 'sum(sluice_router_http_requests_in_flight)',
  promptTokens: 'sum(rate(sluice_inference_prompt_tokens_total[5m]))',
  completionTokens: 'sum(rate(sluice_inference_completion_tokens_total[5m]))',
  routingStale: 'sum(sluice_router_routing_snapshot_age_seconds)',
  deploymentOps: 'sum(rate(sluice_deployment_operations_total[5m]))',
};

export async function GET() {
  if (!serverConfig.prometheusUrl) {
    return NextResponse.json({ available: false, reason: "SLUICE_PROMETHEUS_URL is not configured", metrics: {} });
  }

  const entries = await Promise.all(
    Object.entries(queries).map(async ([name, query]) => {
      const url = new URL("/api/v1/query", serverConfig.prometheusUrl);
      url.searchParams.set("query", query);
      try {
        const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(3000) });
        if (!response.ok) return [name, null] as const;
        const data = (await response.json()) as { status: string; data?: { result?: Array<{ value?: [number, string] }> } };
        const raw = data.data?.result?.[0]?.value?.[1];
        return [name, raw == null ? null : Number(raw)] as const;
      } catch {
        return [name, null] as const;
      }
    }),
  );

  return NextResponse.json({
    available: entries.some(([, value]) => value != null),
    reason: entries.every(([, value]) => value == null) ? "Prometheus returned no data" : null,
    metrics: Object.fromEntries(entries),
    fetchedAt: new Date().toISOString(),
  });
}
