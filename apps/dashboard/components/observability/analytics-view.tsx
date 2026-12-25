"use client";
import { useMemo, useState } from "react";
import { Activity, AlertTriangle, Clock3, Gauge, RefreshCw, Zap } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { MetricCard } from "@/components/shared/metric-card";
import { TimeRange } from "@/components/shared/time-range";
import { ErrorState } from "@/components/shared/error-state";
import { EmptyState } from "@/components/shared/empty-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { ChartCard } from "@/components/charts/chart-shell";
import { LatencyChart, RequestsChart, TokenChart } from "@/components/charts/lazy";
import { OutcomeChart } from "@/components/charts/lazy";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useUsage, ranges, type RangeKey } from "@/lib/api/hooks";
import { aggregateOutcomes, bucketUsage } from "@/lib/format";
import { formatDuration, formatNumber, formatPercent } from "@/lib/utils";
export function AnalyticsView() {
  const [range, setRange] = useState<RangeKey>("24h");
  const { summary, records } = useUsage(range);
  const buckets = useMemo(() => bucketUsage(records.data ?? [], ranges[range].hours), [records.data, range]);
  const outcomes = useMemo(() => Object.entries(aggregateOutcomes(records.data ?? [])).map(([outcome, count]) => ({ outcome: outcome.replaceAll("_", " "), count })).sort((a, b) => b.count - a.count), [records.data]);
  const avgLatency = records.data?.length ? records.data.reduce((sum, record) => sum + record.duration_ms, 0) / records.data.length : null;
  const errorRate = summary.data?.request_count ? summary.data.failed_count / summary.data.request_count : null;
  const tokenRate = summary.data ? summary.data.total_tokens / (ranges[range].hours * 3600) : null;
  const busy = summary.isFetching || records.isFetching;
  if (summary.isError && records.isError) return <ErrorState error={summary.error} onRetry={() => { summary.refetch(); records.refetch(); }} />;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Operations" title="Analytics" description="Usage accounting from the control plane. Token and latency series are built from recorded usage events, not synthetic samples." actions={<><TimeRange value={range} onChange={setRange} /><Button variant="outline" size="sm" onClick={() => { summary.refetch(); records.refetch(); }} loading={busy}><RefreshCw />Refresh</Button></>} />
      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
        <MetricCard label="Requests" value={formatNumber(summary.data?.request_count)} detail={ranges[range].label} icon={Activity} loading={summary.isLoading} />
        <MetricCard label="Success rate" value={summary.data?.request_count ? formatPercent(summary.data.success_count / summary.data.request_count) : "—"} detail={`${formatNumber(summary.data?.success_count)} successful`} icon={Gauge} loading={summary.isLoading} />
        <MetricCard label="Error rate" value={errorRate == null ? "—" : formatPercent(errorRate)} detail={`${formatNumber(summary.data?.failed_count)} failed`} icon={AlertTriangle} loading={summary.isLoading} />
        <MetricCard label="Mean latency" value={formatDuration(avgLatency)} detail="From usage records" icon={Clock3} loading={records.isLoading} />
        <MetricCard label="Tokens" value={formatNumber(summary.data?.total_tokens)} detail="Prompt + completion" icon={Zap} loading={summary.isLoading} />
        <MetricCard label="Token rate" value={tokenRate == null ? "—" : `${tokenRate.toFixed(2)}/s`} detail={`Average over ${ranges[range].label}`} icon={Activity} loading={summary.isLoading} />
      </section>
      <section className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <ChartCard title="Request throughput" description="Successful and failed requests per time bucket" loading={records.isLoading} empty={!records.data?.length}><RequestsChart data={buckets} /></ChartCard>
        <ChartCard title="Outcome distribution" description="Recorded router outcomes" loading={records.isLoading} empty={!outcomes.length}><OutcomeChart data={outcomes} /></ChartCard>
      </section>
      <section className="grid gap-4 lg:grid-cols-2">
        <ChartCard title="Latency percentiles" description="p50, p95, p99 calculated from recorded durations" loading={records.isLoading} empty={!records.data?.length}><LatencyChart data={buckets} /></ChartCard>
        <ChartCard title="Token throughput" description="Token volume per time bucket" loading={records.isLoading} empty={!records.data?.length}><TokenChart data={buckets} /></ChartCard>
      </section>
      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b px-4 py-3"><div><div className="text-sm font-semibold">Recent requests</div><div className="text-xs text-muted-foreground">Newest 25 usage records in the selected range</div></div><span className="text-2xs text-muted-foreground">{formatNumber(records.data?.length)} loaded</span></div>
        {records.isLoading ? <div className="p-4"><Skeleton className="h-40 w-full" /></div> : records.data?.length ? <div className="overflow-x-auto"><table className="data-table w-full"><thead><tr><th>Request</th><th>Model</th><th>Outcome</th><th>Usage</th><th>Tokens</th><th>Duration</th><th>Started</th></tr></thead><tbody>{records.data.slice(0, 25).map((record) => <tr key={record.id}><td><span className="mono text-[10px]">{record.request_id.slice(0, 12)}…</span></td><td><span className="text-xs">{record.requested_model}</span></td><td><StatusBadge status={record.outcome} /></td><td><StatusBadge status={record.usage_status} /></td><td className="text-xs tabular-nums">{formatNumber(record.total_tokens)}</td><td className="text-xs tabular-nums">{formatDuration(record.duration_ms)}</td><td className="whitespace-nowrap text-xs text-muted-foreground">{new Date(record.started_at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</td></tr>)}</tbody></table></div> : <EmptyState icon={Activity} title="No requests in this range" description="Traffic through the OpenAI-compatible router will appear here after usage accounting is ingested." />}
      </Card>
    </div>
  );
}
