"use client";
import { useState } from "react";
import Link from "next/link";
import { Activity, CirclePlay, Layers3, RefreshCw, Server, Square, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { PageHeader } from "@/components/shared/page-header";
import { MetricCard } from "@/components/shared/metric-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState } from "@/components/shared/error-state";
import { EmptyState } from "@/components/shared/empty-state";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { DeploymentForm } from "@/components/deployments/deployment-form";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { queryKeys, useDeployments, useDeploymentStatuses } from "@/lib/api/hooks";
import type { Deployment } from "@/lib/types";
import { formatDate, relativeTime } from "@/lib/utils";

export function DeploymentsView() {
  const deployments = useDeployments();
  const statuses = useDeploymentStatuses(deployments.data);
  const [actionId, setActionId] = useState<number | null>(null);
  const queryClient = useQueryClient();
  const ready = deployments.data?.filter((deployment) => deployment.observed_state === "ready").length ?? 0;
  const healthy = statuses.filter((status) => status.data?.worker_healthy).length;
  const failed = deployments.data?.filter((deployment) => deployment.observed_state === "failed").length ?? 0;
  async function act(deployment: Deployment, action: "start" | "stop" | "delete") {
    setActionId(deployment.id);
    try {
      await apiFetch(action === "delete" ? `/v1/deployments/${deployment.id}` : `/v1/deployments/${deployment.id}/${action}`, { method: action === "delete" ? "DELETE" : "POST" });
      await queryClient.invalidateQueries({ queryKey: queryKeys.deployments });
      await queryClient.invalidateQueries({ queryKey: queryKeys.deploymentStatus(deployment.id) });
      toast.success(action === "start" ? "Deployment start requested" : action === "stop" ? "Deployment stop requested" : "Deployment deleted");
    } catch (error) { toast.error(`Could not ${action} deployment`, { description: errorMessageOf(error) }); }
    finally { setActionId(null); }
  }
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Platform" title="Deployments" description="Lifecycle control for model versions attached to inference workers. Readiness is probed against the live worker endpoint." actions={<DeploymentForm />} />
      {deployments.isError ? <ErrorState error={deployments.error} onRetry={() => deployments.refetch()} /> : deployments.isLoading ? <div className="space-y-3"><Skeleton className="h-20 w-full" /><Skeleton className="h-44 w-full" /></div> : (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Deployments" value={String(deployments.data?.length ?? 0)} detail="Registered workers" icon={Layers3} />
            <MetricCard label="Ready" value={String(ready)} detail="Desired and observed ready" icon={Activity} />
            <MetricCard label="Healthy workers" value={String(healthy)} detail="Passing live probe" icon={Server} />
            <MetricCard label="Failed" value={String(failed)} detail="Require operator attention" icon={Activity} />
          </section>
          <div className="flex justify-end"><Button variant="outline" size="sm" onClick={() => { deployments.refetch(); statuses.forEach((status) => status.refetch()); }} loading={deployments.isFetching}><RefreshCw />Refresh</Button></div>
          {deployments.data?.length ? <Card className="overflow-hidden"><Table><TableHeader><TableRow><TableHead>Deployment</TableHead><TableHead>State</TableHead><TableHead>Worker health</TableHead><TableHead>Runtime</TableHead><TableHead>Worker endpoint</TableHead><TableHead>Updated</TableHead><TableHead /></TableRow></TableHeader><TableBody>{deployments.data.map((deployment, index) => { const status = statuses[index]?.data; return <TableRow key={deployment.id}><TableCell><Link href={`/deployments/${deployment.id}`} className="group block min-w-[180px]"><span className="font-medium group-hover:text-primary">{deployment.name}</span><span className="mono mt-0.5 block text-[10px] text-muted-foreground">#{deployment.id} · version {deployment.model_version_id}</span></Link></TableCell><TableCell><StatusBadge status={deployment.observed_state} /></TableCell><TableCell>{statuses[index]?.isLoading ? <Skeleton className="h-5 w-20" /> : <StatusBadge status={status?.worker_healthy ? "healthy" : status ? "failed" : "unavailable"} label={status?.worker_healthy ? "Healthy" : status ? "Unreachable" : "Unknown"} />}</TableCell><TableCell><span className="text-xs">{deployment.runtime}</span></TableCell><TableCell><span className="mono block max-w-[220px] truncate text-[10px] text-muted-foreground" title={deployment.worker_endpoint}>{deployment.worker_endpoint}</span></TableCell><TableCell><span className="whitespace-nowrap text-xs text-muted-foreground" title={formatDate(deployment.updated_at)}>{relativeTime(deployment.updated_at)}</span></TableCell><TableCell><div className="flex justify-end gap-1">{(deployment.observed_state === "stopped" || deployment.observed_state === "failed" || deployment.observed_state === "pending") ? <Button variant="ghost" size="icon-sm" onClick={() => act(deployment, "start")} loading={actionId === deployment.id} aria-label={`Start ${deployment.name}`}><CirclePlay /></Button> : null}{deployment.observed_state === "ready" ? <Button variant="ghost" size="icon-sm" onClick={() => act(deployment, "stop")} loading={actionId === deployment.id} aria-label={`Stop ${deployment.name}`}><Square /></Button> : null}{deployment.observed_state === "stopped" ? <ConfirmDialog trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${deployment.name}`}><Trash2 /></Button>} title="Delete this deployment?" description="Only stopped deployments can be deleted. The worker process itself is external and is not terminated by Sluice." confirmLabel="Delete deployment" destructive onConfirm={() => act(deployment, "delete")} /> : null}</div></TableCell></TableRow>; })}</TableBody></Table></Card> : <EmptyState icon={Layers3} title="No deployments" description="Create a deployment for a registered model version. The worker endpoint must already be running and reachable from the control plane." action={<DeploymentForm />} />}
        </>
      )}
    </div>
  );
}
