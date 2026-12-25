"use client";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowUpRight, CircleGauge, ExternalLink, Info, RefreshCw, ShieldCheck, TriangleAlert } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { ErrorState } from "@/components/shared/error-state";
import { MetricCard } from "@/components/shared/metric-card";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useObservabilityMetrics } from "@/lib/api/hooks";
import { formatDuration, formatNumber, formatPercent } from "@/lib/utils";
import Link from "next/link";

type Config = { links: { grafana: string; prometheusConfigured: boolean } };
const labels: Record<string, { label: string; detail: string }> = {
  requestRate: { label: "Request rate", detail: "Router requests / second · 5m" },
  errorRate: { label: "Error rate", detail: "5xx share of router traffic · 5m" },
  p95Latency: { label: "P95 latency", detail: "Router HTTP duration · 5m" },
  inFlight: { label: "In-flight", detail: "Requests currently active" },
  promptTokens: { label: "Prompt tokens", detail: "Tokens / second · 5m" },
  completionTokens: { label: "Completion tokens", detail: "Tokens / second · 5m" },
  routingStale: { label: "Snapshot age", detail: "Routing snapshot age" },
  deploymentOps: { label: "Deployment ops", detail: "Lifecycle operations / second · 5m" },
};
export function MetricsView() {
  const metrics = useObservabilityMetrics();
  const config = useQuery({ queryKey: ["dashboard-config"], queryFn: async () => { const response = await fetch("/api/dashboard/config"); if (!response.ok) throw new Error("Config unavailable"); return response.json() as Promise<Config>; }, staleTime: 300_000 });
  if (metrics.isError) return <ErrorState error={metrics.error} onRetry={() => metrics.refetch()} />;
  const data = metrics.data;
  function display(key: string, value: number | null | undefined): string {
    if (value == null || Number.isNaN(value)) return "—";
    if (key === "errorRate") return formatPercent(value);
    if (key === "p95Latency") return formatDuration(value * 1000);
    if (key === "routingStale") return formatDuration(value * 1000);
    return formatNumber(value);
  }
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Operations" title="Metrics" description="Live Prometheus signals for the router and control plane. Queries are allowlisted and proxied server-side; Prometheus is never exposed to the browser." actions={<><Button variant="outline" size="sm" onClick={() => metrics.refetch()} loading={metrics.isFetching}><RefreshCw />Refresh</Button>{config.data?.links.grafana ? <Button asChild size="sm"><a href={config.data.links.grafana} target="_blank" rel="noreferrer">Grafana<ExternalLink /></a></Button> : null}</>} />
      {!data ? <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, index) => <Skeleton key={index} className="h-28 w-full" />)}</div> : !data.available ? (
        <Card><CardHeader><CardTitle className="flex items-center gap-2"><TriangleAlert className="size-4 text-warning" />Prometheus unavailable</CardTitle><CardDescription>{data.reason ?? "The observability backend returned no samples."}</CardDescription></CardHeader><CardContent className="space-y-3 text-xs text-muted-foreground"><p>Start Prometheus with <code className="mono rounded bg-muted px-1 py-0.5">docker compose up -d prometheus</code> and set <code className="mono rounded bg-muted px-1 py-0.5">SLUICE_PROMETHEUS_URL</code> for the dashboard.</p><p>The Metrics page never substitutes fabricated values. Usage-based analytics remain available from the control plane.</p><Button asChild variant="outline" size="sm"><Link href="/analytics">Open usage analytics<ArrowUpRight /></Link></Button></CardContent></Card>
      ) : (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{Object.entries(labels).map(([key, meta]) => <MetricCard key={key} label={meta.label} value={display(key, data.metrics[key])} detail={meta.detail} icon={key === "errorRate" ? TriangleAlert : CircleGauge} />)}</section>
          <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
            <Card><CardHeader><CardTitle>Telemetry pipeline</CardTitle><CardDescription>Where these signals originate.</CardDescription></CardHeader><CardContent className="space-y-3 text-xs"><div className="flex items-start gap-3 rounded-md border p-3"><Activity className="mt-0.5 size-4 text-primary" /><div><div className="font-medium">Prometheus scrape</div><div className="mt-0.5 text-2xs text-muted-foreground">API and router expose /metrics. The dashboard issues 8 allowlisted PromQL queries through a server-only proxy.</div></div></div><div className="flex items-start gap-3 rounded-md border p-3"><ShieldCheck className="mt-0.5 size-4 text-success" /><div><div className="font-medium">Access boundary</div><div className="mt-0.5 text-2xs text-muted-foreground">No arbitrary query text is accepted from the browser. Prometheus administrative endpoints are not proxied.</div></div></div><div className="flex items-start gap-3 rounded-md border p-3"><Info className="mt-0.5 size-4 text-muted-foreground" /><div><div className="font-medium">OpenTelemetry and logs</div><div className="mt-0.5 text-2xs text-muted-foreground">Collector and Grafana are provisioned, but there is no trace/log query API in the current backend. Those views are marked planned.</div></div></div></CardContent></Card>
            <Card><CardHeader><CardTitle>Raw allowlisted values</CardTitle><CardDescription>Last successful query response.</CardDescription></CardHeader><CardContent><div className="divide-y rounded-md border">{Object.entries(data.metrics).map(([key, value]) => <div key={key} className="flex items-center justify-between px-3 py-2 text-xs"><span className="text-muted-foreground">{labels[key]?.label ?? key}</span><span className="mono tabular-nums">{value == null ? "no data" : String(Number(value.toFixed(6)))}</span></div>)}</div><p className="mt-2 text-2xs text-muted-foreground">Fetched {new Date(data.fetchedAt).toLocaleTimeString()}</p></CardContent></Card>
          </div>
        </>
      )}
    </div>
  );
}
