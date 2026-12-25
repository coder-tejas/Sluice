"use client";
import Link from "next/link";
import { Cpu, Info, RefreshCw, Server, ShieldQuestion } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { MetricCard } from "@/components/shared/metric-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState } from "@/components/shared/error-state";
import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useDeployments, useDeploymentStatuses } from "@/lib/api/hooks";
import { relativeTime } from "@/lib/utils";

export default function WorkersPage() {
  const deployments = useDeployments();
  const statuses = useDeploymentStatuses(deployments.data);
  const healthy = statuses.filter((status) => status.data?.worker_healthy).length;
  const uniqueEndpoints = new Set((deployments.data ?? []).map((deployment) => deployment.worker_endpoint)).size;
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Platform" title="Workers" description="Inference workers are external processes attached through deployment records. Sluice probes readiness but does not currently manage worker registration or host hardware telemetry." actions={<Button variant="outline" size="sm" onClick={() => { deployments.refetch(); statuses.forEach((status) => status.refetch()); }} loading={deployments.isFetching}><RefreshCw />Probe all</Button>} />
      {deployments.isError ? <ErrorState error={deployments.error} onRetry={() => deployments.refetch()} /> : deployments.isLoading ? <div className="space-y-3"><Skeleton className="h-20 w-full" /><Skeleton className="h-44 w-full" /></div> : deployments.data?.length ? (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Worker endpoints" value={String(uniqueEndpoints)} detail="Unique deployment targets" icon={Server} />
            <MetricCard label="Healthy" value={String(healthy)} detail="Passing live readiness" icon={Cpu} />
            <MetricCard label="Unhealthy" value={String(statuses.filter((status) => status.data && !status.data.worker_healthy).length)} detail="Endpoint did not answer" icon={ShieldQuestion} />
            <MetricCard label="Attached deployments" value={String(deployments.data.length)} detail="Workers can serve multiple" icon={Server} />
          </section>
          <Card className="overflow-hidden">
            <Table><TableHeader><TableRow><TableHead>Worker / deployment</TableHead><TableHead>Runtime</TableHead><TableHead>Health</TableHead><TableHead>Last probe</TableHead><TableHead>CPU</TableHead><TableHead>Memory</TableHead><TableHead>GPU / VRAM</TableHead><TableHead>Active requests</TableHead></TableRow></TableHeader>
              <TableBody>{deployments.data.map((deployment, index) => { const status = statuses[index]?.data; return <TableRow key={deployment.id}><TableCell><Link href={`/deployments/${deployment.id}`} className="group block"><span className="font-medium group-hover:text-primary">{deployment.name}</span><span className="mono mt-0.5 block max-w-[260px] truncate text-[10px] text-muted-foreground" title={deployment.worker_endpoint}>{deployment.worker_endpoint}</span></Link></TableCell><TableCell><span className="text-xs">{deployment.runtime}</span></TableCell><TableCell>{statuses[index]?.isLoading ? <Skeleton className="h-5 w-20" /> : <StatusBadge status={status?.worker_healthy ? "healthy" : status ? "failed" : "unavailable"} />}</TableCell><TableCell><span className="whitespace-nowrap text-xs text-muted-foreground">{relativeTime(status?.last_health_check_at ?? deployment.last_health_check_at)}</span></TableCell><TableCell><UnavailableCell /></TableCell><TableCell><UnavailableCell /></TableCell><TableCell><UnavailableCell /></TableCell><TableCell><UnavailableCell /></TableCell></TableRow>; })}</TableBody>
            </Table>
          </Card>
          <Card><CardHeader><CardTitle className="flex items-center gap-2"><Info className="size-4" />Worker management boundary</CardTitle><CardDescription>What this page can and cannot do today.</CardDescription></CardHeader><CardContent className="grid gap-3 text-xs sm:grid-cols-3"><div className="rounded-md border p-3"><div className="font-medium">Available</div><p className="mt-1 text-2xs leading-5 text-muted-foreground">Deployment endpoint, runtime, desired/observed state, live health probe, and last health check.</p></div><div className="rounded-md border p-3"><div className="font-medium">Not exposed</div><p className="mt-1 text-2xs leading-5 text-muted-foreground">CPU, memory, GPU model, VRAM, cache utilization, and active request counters from worker hosts.</p></div><div className="rounded-md border p-3"><div className="font-medium">Not implemented</div><p className="mt-1 text-2xs leading-5 text-muted-foreground">Remote worker registration, draining, and process management. Use deployment creation and the external worker runtime.</p></div></CardContent></Card>
        </>
      ) : <EmptyState icon={Server} title="No workers attached" description="Workers appear when a deployment references a reachable inference endpoint. Sluice does not currently provide a separate worker registration API." action={<Button asChild size="sm" variant="outline"><Link href="/deployments">Open deployments</Link></Button>} />}
    </div>
  );
}
function UnavailableCell() { return <span className="text-2xs text-muted-foreground/70">Unavailable</span>; }
