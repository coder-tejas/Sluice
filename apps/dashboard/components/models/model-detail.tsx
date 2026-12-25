"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, Boxes, Database, Layers3, Trash2, TriangleAlert } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { StatusBadge } from "@/components/shared/status-badge";
import { VersionForm } from "@/components/models/version-form";
import { ErrorState } from "@/components/shared/error-state";
import { EmptyState } from "@/components/shared/empty-state";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { JsonViewer } from "@/components/shared/json-viewer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { queryKeys, useArtifacts, useDeployments, useModel, useVersions } from "@/lib/api/hooks";
import { formatBytes, formatDate, formatNumber, truncateMiddle } from "@/lib/utils";

export function ModelDetail({ slug }: { slug: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const model = useModel(slug);
  const versions = useVersions(slug);
  const deployments = useDeployments();
  const artifacts = useArtifacts();
  const [deleting, setDeleting] = useState(false);
  const modelDeploymentIds = new Set((versions.data ?? []).map((version) => version.id));
  const relatedDeployments = (deployments.data ?? []).filter((deployment) => modelDeploymentIds.has(deployment.model_version_id));
  const relatedArtifacts = (artifacts.data ?? []).filter((artifact) => (versions.data ?? []).some((version) => version.artifact_id === artifact.id));

  async function deleteModel() {
    setDeleting(true);
    try {
      await apiFetch<void>(`/v1/models/${encodeURIComponent(slug)}`, { method: "DELETE" });
      await queryClient.invalidateQueries({ queryKey: queryKeys.models });
      toast.success("Model deleted"); router.push("/models");
    } catch (error) { toast.error("Could not delete model", { description: errorMessageOf(error) }); }
    finally { setDeleting(false); }
  }
  async function deleteVersion(version: string) {
    try {
      await apiFetch<void>(`/v1/models/${encodeURIComponent(slug)}/versions/${encodeURIComponent(version)}`, { method: "DELETE" });
      await queryClient.invalidateQueries({ queryKey: queryKeys.versions(slug) });
      toast.success(`Version ${version} deleted`);
    } catch (error) { toast.error("Could not delete version", { description: errorMessageOf(error) }); }
  }

  if (model.isError) return <ErrorState error={model.error} onRetry={() => model.refetch()} title="Model not found or unavailable" />;
  if (model.isLoading) return <div className="space-y-4"><Skeleton className="h-14 w-80" /><Skeleton className="h-10 w-72" /><Skeleton className="h-52 w-full" /></div>;
  if (!model.data) return null;
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-muted-foreground"><Link href="/models" className="inline-flex items-center gap-1 hover:text-foreground"><ArrowLeft className="size-3" />Models</Link></div>
      <PageHeader eyebrow={model.data.model_type} title={model.data.name} description={model.data.description ?? "No description was provided for this model."} actions={<><VersionForm slug={slug} /><ConfirmDialog trigger={<Button variant="outline" size="sm" className="text-destructive"><Trash2 />Delete</Button>} title="Delete this model?" description="This permanently removes the model and its registry versions. Deployments and referenced artifacts must be removed first; the backend enforces those restrictions." confirmLabel="Delete model" destructive onConfirm={deleteModel} loading={deleting} /></>} />
      <div className="flex flex-wrap items-center gap-2"><Badge variant="outline" className="mono">{model.data.slug}</Badge><Badge variant="outline">{model.data.task}</Badge><span className="text-2xs text-muted-foreground">Registered {formatDate(model.data.created_at)}</span></div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Card className="p-4"><div className="flex items-center gap-2 text-2xs uppercase tracking-wider text-muted-foreground"><Boxes className="size-3.5" />Versions</div><div className="mt-2 text-xl font-semibold">{formatNumber(versions.data?.length)}</div></Card>
        <Card className="p-4"><div className="flex items-center gap-2 text-2xs uppercase tracking-wider text-muted-foreground"><Layers3 className="size-3.5" />Deployments</div><div className="mt-2 text-xl font-semibold">{formatNumber(relatedDeployments.length)}</div></Card>
        <Card className="p-4"><div className="flex items-center gap-2 text-2xs uppercase tracking-wider text-muted-foreground"><Database className="size-3.5" />Artifacts</div><div className="mt-2 text-xl font-semibold">{formatNumber(relatedArtifacts.length)}</div></Card>
      </div>
      <Tabs defaultValue="overview">
        <TabsList className="flex w-full justify-start overflow-x-auto sm:w-auto"><TabsTrigger value="overview">Overview</TabsTrigger><TabsTrigger value="versions">Versions</TabsTrigger><TabsTrigger value="artifacts">Artifacts</TabsTrigger><TabsTrigger value="deployments">Deployments</TabsTrigger><TabsTrigger value="configuration">Configuration</TabsTrigger></TabsList>
        <TabsContent value="overview">
          <div className="grid gap-4 lg:grid-cols-2">
            <Card><CardHeader><CardTitle>Model metadata</CardTitle><CardDescription>Registry fields stored by the control plane.</CardDescription></CardHeader><CardContent><dl className="grid grid-cols-[120px_1fr] gap-y-3 text-xs"><dt className="text-muted-foreground">Registry ID</dt><dd className="mono">{model.data.id}</dd><dt className="text-muted-foreground">Slug</dt><dd className="mono">{model.data.slug}</dd><dt className="text-muted-foreground">Model type</dt><dd>{model.data.model_type}</dd><dt className="text-muted-foreground">Task</dt><dd>{model.data.task}</dd><dt className="text-muted-foreground">Created</dt><dd>{formatDate(model.data.created_at)}</dd></dl></CardContent></Card>
            <Card><CardHeader><CardTitle>Deployment readiness</CardTitle><CardDescription>Versions must reference a verified artifact.</CardDescription></CardHeader><CardContent>{versions.data?.some((version) => version.artifact_id) ? <div className="flex items-start gap-3 rounded-md border border-success/25 bg-success/5 p-3"><Boxes className="mt-0.5 size-4 text-success" /><div><div className="text-xs font-medium">Artifact-backed versions available</div><div className="mt-1 text-2xs text-muted-foreground">Create a deployment from a version ID in the Deployments console.</div></div></div> : <div className="flex items-start gap-3 rounded-md border border-warning/30 bg-warning/5 p-3"><TriangleAlert className="mt-0.5 size-4 text-warning" /><div><div className="text-xs font-medium">No managed artifacts yet</div><div className="mt-1 text-2xs text-muted-foreground">Upload and verify an artifact, then register a version that references it.</div></div></div>}</CardContent></Card>
          </div>
        </TabsContent>
        <TabsContent value="versions">
          {versions.isError ? <ErrorState error={versions.error} onRetry={() => versions.refetch()} /> : versions.data?.length ? <Card className="overflow-hidden"><Table><TableHeader><TableRow><TableHead>Version</TableHead><TableHead>Runtime hint</TableHead><TableHead>Artifact</TableHead><TableHead>Format</TableHead><TableHead>Size</TableHead><TableHead>Checksum</TableHead><TableHead>Created</TableHead><TableHead /></TableRow></TableHeader><TableBody>{versions.data.map((version) => <TableRow key={version.id}><TableCell className="font-medium">{version.version}</TableCell><TableCell><Badge variant="outline">{version.runtime}</Badge></TableCell><TableCell><span className="mono text-[10px]">{version.artifact_id ? `artifact://${version.artifact_id}` : truncateMiddle(version.artifact_uri, 30, 8)}</span></TableCell><TableCell><Badge variant="secondary">{version.artifact_format}</Badge></TableCell><TableCell className="whitespace-nowrap text-xs">{formatBytes(version.artifact_size_bytes)}</TableCell><TableCell><span className="mono text-[10px] text-muted-foreground" title={version.artifact_checksum ?? undefined}>{version.artifact_checksum ? truncateMiddle(version.artifact_checksum, 14, 6) : "—"}</span></TableCell><TableCell className="whitespace-nowrap text-xs text-muted-foreground">{formatDate(version.created_at)}</TableCell><TableCell><ConfirmDialog trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete version ${version.version}`}><Trash2 /></Button>} title={`Delete version ${version.version}?`} description="Versions tied to a deployment cannot be deleted. This action is permanent." confirmLabel="Delete version" destructive onConfirm={() => deleteVersion(version.version)} /></TableCell></TableRow>)}</TableBody></Table></Card> : <EmptyState icon={Boxes} title="No versions registered" description="Register a version backed by a ready artifact to make this model deployable." action={<VersionForm slug={slug} />} />}
        </TabsContent>
        <TabsContent value="artifacts">
          {relatedArtifacts.length ? <div className="grid gap-3 sm:grid-cols-2">{relatedArtifacts.map((artifact) => <Card key={artifact.id} className="p-4"><div className="flex items-start justify-between gap-3"><div><div className="text-sm font-medium">{artifact.name}</div><div className="mt-1 text-2xs text-muted-foreground">{artifact.artifact_format} · {formatBytes(artifact.size_bytes)}</div></div><StatusBadge status={artifact.status} /></div><div className="mono mt-3 truncate text-[10px] text-muted-foreground">{artifact.sha256 ?? "No checksum"}</div><Link href={`/artifacts?artifact=${artifact.id}`} className="mt-3 inline-block text-2xs text-primary hover:underline">Open artifact</Link></Card>)}</div> : <EmptyState icon={Database} title="No associated artifacts" description="Artifacts appear here when a version references them through artifact_id." action={<Button asChild size="sm" variant="outline"><Link href="/artifacts">Open artifacts</Link></Button>} />}
        </TabsContent>
        <TabsContent value="deployments">
          {relatedDeployments.length ? <Card className="overflow-hidden"><Table><TableHeader><TableRow><TableHead>Deployment</TableHead><TableHead>Runtime</TableHead><TableHead>Worker</TableHead><TableHead>State</TableHead><TableHead>Updated</TableHead></TableRow></TableHeader><TableBody>{relatedDeployments.map((deployment) => <TableRow key={deployment.id}><TableCell><Link href={`/deployments/${deployment.id}`} className="font-medium hover:text-primary">{deployment.name}</Link></TableCell><TableCell><Badge variant="outline">{deployment.runtime}</Badge></TableCell><TableCell><span className="mono text-[10px]">{deployment.worker_endpoint}</span></TableCell><TableCell><StatusBadge status={deployment.observed_state} /></TableCell><TableCell className="text-xs text-muted-foreground">{formatDate(deployment.updated_at)}</TableCell></TableRow>)}</TableBody></Table></Card> : <EmptyState icon={Layers3} title="No deployments" description="Create a deployment for one of this model's versions in the deployment console." action={<Button asChild size="sm" variant="outline"><Link href="/deployments">Open deployments</Link></Button>} />}
        </TabsContent>
        <TabsContent value="configuration"><Card><CardHeader><CardTitle>Model metadata JSON</CardTitle><CardDescription>Arbitrary registry metadata. Runtime configuration lives on each version.</CardDescription></CardHeader><CardContent><JsonViewer value={model.data.metadata} /></CardContent></Card></TabsContent>
      </Tabs>
    </div>
  );
}
