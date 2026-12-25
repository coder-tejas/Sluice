"use client";
import { useState } from "react";
import Link from "next/link";
import { Activity, ArrowUpRight, Boxes, CircleGauge, Database, Layers3, RefreshCw, Server, Sparkles, TriangleAlert, Zap } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { MetricCard } from "@/components/shared/metric-card";
import { TimeRange } from "@/components/shared/time-range";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState } from "@/components/shared/error-state";
import { ChartCard } from "@/components/charts/chart-shell";
import { LatencyChart, RequestsChart, TokenChart } from "@/components/charts/lazy";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useArtifacts, useDeployments, useDeploymentStatuses, useHealth, useModels, useUsage, type RangeKey } from "@/lib/api/hooks";
import { ranges } from "@/lib/api/hooks";
import { publicConfig } from "@/lib/env";
import { bucketUsage } from "@/lib/format";
import { formatBytes, formatDuration, formatNumber, formatPercent, relativeTime } from "@/lib/utils";

export default function OverviewPage() {
  const [range, setRange] = useState<RangeKey>("24h");
  const health = useHealth();
  const models = useModels();
  const deployments = useDeployments();
  const artifacts = useArtifacts();
  const { summary, records } = useUsage(range);
  const statuses = useDeploymentStatuses(deployments.data);
  const statusQueries = statuses;
  const buckets = bucketUsage(records.data ?? [], ranges[range].hours);
  const hasUsage = (records.data?.length ?? 0) > 0;
  const quota = publicConfig.artifactQuotaBytes;
  const storage = (artifacts.data ?? []).reduce((sum, artifact) => sum + artifact.size_bytes, 0);
  const healthyWorkers = statusQueries.filter((status) => status.data?.worker_healthy).length;
  const readyDeployments = deployments.data?.filter((deployment) => deployment.observed_state === "ready").length ?? 0;
  const errorRate = summary.data && summary.data.request_count > 0 ? summary.data.failed_count / summary.data.request_count : null;
  const requestRate = summary.data ? summary.data.request_count / ranges[range].hours : null;
  const avgLatency = records.data?.length ? records.data.reduce((sum, record) => sum + record.duration_ms, 0) / records.data.length : null;
  const lastActivity = deployments.data?.slice().sort((a, b) => +new Date(b.updated_at) - +new Date(a.updated_at)).slice(0, 5) ?? [];
  const recentModels = models.data?.slice().sort((a, b) => +new Date(b.created_at) - +new Date(a.created_at)).slice(0, 5) ?? [];
  const anyError = models.isError && deployments.isError && artifacts.isError && summary.isError;
  const refreshing = models.isFetching || deployments.isFetching || summary.isFetching || records.isFetching;

  if (anyError) return <ErrorState error={models.error ?? deployments.error ?? summary.error} onRetry={() => { models.refetch(); deployments.refetch(); summary.refetch(); }} />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Control plane"
        title="System overview"
        description="Registry, runtime, artifact, and inference health from the live Sluice control plane."
        actions={<><TimeRange value={range} onChange={setRange} /><Button variant="outline" size="sm" onClick={() => { health.refetch(); models.refetch(); deployments.refetch(); artifacts.refetch(); summary.refetch(); records.refetch(); }} loading={refreshing}><RefreshCw />Refresh</Button></>}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-card px-4 py-3">
        <div className="flex items-center gap-3">
          <span className={`relative flex size-2 ${health.isSuccess ? "" : "opacity-70"}`}><span className={`absolute inline-flex size-full rounded-full ${health.isSuccess ? "animate-ping bg-success/50" : "bg-destructive/40"}`} /><span className={`relative inline-flex size-2 rounded-full ${health.isSuccess ? "bg-success" : health.isError ? "bg-destructive" : "bg-warning"}`} /></span>
          <div><div className="text-xs font-medium">{health.isLoading ? "Checking platform health" : health.isSuccess ? "All control-plane checks passing" : health.isError ? "Control plane unavailable" : "Unknown platform state"}</div><div className="text-2xs text-muted-foreground">{health.isSuccess ? "PostgreSQL readiness check passed" : health.isError ? "The dashboard is showing cached or unavailable data" : "Waiting for a readiness response"}</div></div>
        </div>
        <Badge variant={health.isSuccess ? "success" : health.isError ? "danger" : "warning"}>{health.isSuccess ? "Operational" : health.isError ? "Degraded" : "Checking"}</Badge>
      </div>

      <section aria-label="Platform metrics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <MetricCard label="Registered models" value={formatNumber(models.data?.length)} detail="Model registry" icon={Boxes} loading={models.isLoading} />
        <MetricCard label="Active deployments" value={formatNumber(readyDeployments)} detail={`${deployments.data?.length ?? 0} total`} icon={Layers3} loading={deployments.isLoading} />
        <MetricCard label="Healthy workers" value={formatNumber(healthyWorkers)} detail="Live readiness probes" icon={Server} loading={deployments.isLoading || statusQueries.some((status) => status.isLoading)} />
        <MetricCard label="Requests" value={formatNumber(summary.data?.request_count)} detail={`${requestRate?.toFixed(1) ?? "—"}/hour · ${ranges[range].label}`} icon={Activity} loading={summary.isLoading} />
        <MetricCard label="Token volume" value={formatNumber(summary.data?.total_tokens)} detail={`${formatNumber(summary.data?.prompt_tokens)} in · ${formatNumber(summary.data?.completion_tokens)} out`} icon={Zap} loading={summary.isLoading} />
        <MetricCard label="Error rate" value={errorRate == null ? "—" : formatPercent(errorRate)} detail={summary.data ? `${formatNumber(summary.data.failed_count)} failed requests` : undefined} icon={TriangleAlert} loading={summary.isLoading} />
      </section>

      <section className="grid gap-4 xl:grid-cols-[minmax(0,1.7fr)_minmax(280px,.8fr)]">
        <ChartCard title="Request volume" description={`Successful and failed inference requests · ${ranges[range].label}`} loading={records.isLoading} empty={!hasUsage}>
          <RequestsChart data={buckets} />
        </ChartCard>
        <Card>
          <CardHeader className="flex-row items-start justify-between gap-2 pb-2"><div><CardTitle>Deployment health</CardTitle><CardDescription>Observed lifecycle states</CardDescription></div><Button asChild size="sm" variant="ghost"><Link href="/deployments" aria-label="View deployments"><ArrowUpRight /></Link></Button></CardHeader>
          <CardContent className="pt-3">
            {deployments.isLoading ? <div className="space-y-2"><Skeleton className="h-8 w-full" /><Skeleton className="h-8 w-full" /><Skeleton className="h-8 w-full" /></div> : (
              <div className="space-y-3">
                {(["ready", "starting", "failed", "stopped", "pending"] as const).map((state) => {
                  const count = deployments.data?.filter((deployment) => deployment.observed_state === state).length ?? 0;
                  return <div key={state} className="flex items-center justify-between gap-3"><StatusBadge status={state} /><div className="flex flex-1 items-center gap-2"><div className="h-1 flex-1 overflow-hidden rounded-full bg-muted"><div className={`h-full rounded-full ${state === "ready" ? "bg-success" : state === "failed" ? "bg-destructive" : state === "stopped" ? "bg-muted-foreground/30" : "bg-warning"}`} style={{ width: `${deployments.data?.length ? (count / deployments.data.length) * 100 : 0}%` }} /></div><span className="w-6 text-right text-xs tabular-nums text-muted-foreground">{count}</span></div></div>;
                })}
                {!deployments.isLoading && !deployments.data?.length ? <div className="py-6 text-center text-xs text-muted-foreground">No deployments registered.</div> : null}
              </div>
            )}
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-4 lg:grid-cols-2 xl:grid-cols-[1.2fr_1fr_1fr]">
        <ChartCard title="Latency percentiles" description="End-to-end request duration" loading={records.isLoading} empty={!hasUsage}>
          <LatencyChart data={buckets} />
          <div className="mt-3 grid grid-cols-3 gap-2 border-t pt-3 text-center">
            <div><div className="text-2xs uppercase tracking-wider text-muted-foreground">Mean</div><div className="mt-1 text-sm font-medium tabular-nums">{formatDuration(avgLatency)}</div></div>
            {(["p50", "p95", "p99"] as const).map((key) => { const values = buckets.map((bucket) => bucket[key]).filter(Boolean); return <div key={key}><div className="text-2xs uppercase tracking-wider text-muted-foreground">{key}</div><div className="mt-1 text-sm font-medium tabular-nums">{formatDuration(values.length ? Math.max(...values) : null)}</div></div>; })}
          </div>
        </ChartCard>
        <ChartCard title="Token usage" description={`Prompt + completion · ${ranges[range].label}`} loading={records.isLoading} empty={!hasUsage}>
          <TokenChart data={buckets} />
          <div className="mt-4 space-y-3 border-t pt-3">
            <div className="flex items-center justify-between text-xs"><span className="text-muted-foreground">Prompt tokens</span><span className="font-medium tabular-nums">{formatNumber(summary.data?.prompt_tokens)}</span></div>
            <div className="flex items-center justify-between text-xs"><span className="text-muted-foreground">Completion tokens</span><span className="font-medium tabular-nums">{formatNumber(summary.data?.completion_tokens)}</span></div>
            <div className="flex items-center justify-between text-xs"><span className="text-muted-foreground">Streaming requests</span><span className="font-medium tabular-nums">{formatNumber(summary.data?.streaming_count)}</span></div>
          </div>
        </ChartCard>
        <Card>
          <CardHeader className="pb-3"><CardTitle>Worker health</CardTitle><CardDescription>Live probes from deployment endpoints</CardDescription></CardHeader>
          <CardContent className="space-y-3 pt-0">
            {(deployments.data ?? []).slice(0, 4).map((deployment, index) => {
              const status = statusQueries[index]?.data;
              return <Link key={deployment.id} href={`/deployments/${deployment.id}`} className="block rounded-md border p-2.5 transition-colors hover:bg-muted/40"><div className="flex items-center justify-between gap-2"><span className="truncate text-xs font-medium">{deployment.name}</span><StatusBadge status={status?.worker_healthy ? "healthy" : status ? "failed" : deployment.observed_state} label={status?.worker_healthy ? "Healthy" : status ? "Unhealthy" : undefined} /></div><div className="mono mt-1 truncate text-[10px] text-muted-foreground">{deployment.worker_endpoint}</div></Link>;
            })}
            {!deployments.isLoading && !deployments.data?.length ? <div className="py-6 text-center text-xs text-muted-foreground">No workers registered.</div> : null}
            <div className="rounded-md border border-dashed p-2.5 text-2xs leading-4 text-muted-foreground">GPU, VRAM, CPU, and memory metrics require a worker metrics API. Sluice does not expose host hardware telemetry yet.</div>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-start justify-between pb-2"><div><CardTitle>Recent deployment activity</CardTitle><CardDescription>Latest state transitions across runtimes</CardDescription></div><Button asChild variant="ghost" size="sm"><Link href="/deployments">View all<ArrowUpRight /></Link></Button></CardHeader>
          <CardContent className="pt-2">
            {deployments.isLoading ? <div className="space-y-2"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div> : lastActivity.length ? <div className="divide-y">{lastActivity.map((deployment) => <Link href={`/deployments/${deployment.id}`} key={deployment.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0"><div className="min-w-0"><div className="truncate text-xs font-medium">{deployment.name}</div><div className="mt-0.5 text-2xs text-muted-foreground">{relativeTime(deployment.updated_at)} · {deployment.runtime}</div></div><StatusBadge status={deployment.observed_state} /></Link>)}</div> : <div className="py-8 text-center text-xs text-muted-foreground">No deployment activity.</div>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row items-start justify-between pb-2"><div><CardTitle>Registry activity</CardTitle><CardDescription>Recently registered models</CardDescription></div><Button asChild variant="ghost" size="sm"><Link href="/models">View all<ArrowUpRight /></Link></Button></CardHeader>
          <CardContent className="pt-2">
            {models.isLoading ? <div className="space-y-2"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div> : recentModels.length ? <div className="divide-y">{recentModels.map((model) => <Link href={`/models/${model.slug}`} key={model.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0"><div className="min-w-0"><div className="truncate text-xs font-medium">{model.name}</div><div className="mt-0.5 text-2xs text-muted-foreground">{relativeTime(model.created_at)} · {model.task}</div></div><Badge variant="outline">{model.model_type}</Badge></Link>)}</div> : <div className="py-8 text-center text-xs text-muted-foreground">No models registered.</div>}
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-4 lg:grid-cols-[1fr_1fr_1fr]">
        <Card className="p-4">
          <div className="flex items-center gap-2 text-xs font-medium"><Database className="size-4 text-muted-foreground" />Artifact storage</div>
          {artifacts.isLoading ? <Skeleton className="mt-3 h-7 w-24" /> : <div className="mt-2 text-xl font-semibold tabular-nums">{formatBytes(storage)}</div>}
          <div className="mt-1 text-2xs text-muted-foreground">{artifacts.data?.length ?? 0} artifacts{quota ? ` · ${formatBytes(quota)} quota` : " · quota not exposed"}</div>
          {quota ? <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary" style={{ width: `${Math.min(100, (storage / quota) * 100)}%` }} /></div> : null}
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-xs font-medium"><CircleGauge className="size-4 text-muted-foreground" />Inference quality</div>
          {summary.isLoading ? <Skeleton className="mt-3 h-7 w-24" /> : <div className="mt-2 text-xl font-semibold tabular-nums">{summary.data?.request_count ? formatPercent(summary.data.success_count / summary.data.request_count) : "—"}</div>}
          <div className="mt-1 text-2xs text-muted-foreground">Success rate · {formatNumber(summary.data?.failed_count)} failures</div>
          <Link href="/analytics" className="mt-3 inline-flex items-center gap-1 text-2xs text-primary hover:underline">Open analytics<ArrowUpRight className="size-3" /></Link>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-xs font-medium"><Sparkles className="size-4 text-muted-foreground" />Active alerts</div>
          <div className="mt-2 text-sm text-muted-foreground">Unavailable</div>
          <div className="mt-1 text-2xs leading-4 text-muted-foreground">Sluice does not expose a Prometheus alerts API to the dashboard. Use the provisioned Grafana alerting view.</div>
          <Link href="/metrics" className="mt-3 inline-flex items-center gap-1 text-2xs text-primary hover:underline">Open metrics<ArrowUpRight className="size-3" /></Link>
        </Card>
      </section>
    </div>
  );
}
