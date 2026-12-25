"use client";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Database, Download, HardDrive, ShieldCheck, UploadCloud } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { PageHeader } from "@/components/shared/page-header";
import { MetricCard } from "@/components/shared/metric-card";
import { ErrorState } from "@/components/shared/error-state";
import { EmptyState } from "@/components/shared/empty-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { CopyButton } from "@/components/shared/copy-button";
import { ArtifactUploader } from "@/components/artifacts/artifact-uploader";
import { ArtifactsTable } from "@/components/artifacts/artifacts-table";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { useArtifacts } from "@/lib/api/hooks";
import type { Artifact, ArtifactDownload } from "@/lib/types";
import { formatBytes, formatDate, formatPercent, truncateMiddle } from "@/lib/utils";
import { toast } from "sonner";

type DashboardConfig = { artifact: { quotaBytes: number; multipartThresholdBytes: number; partSizeBytes: number } };

export function ArtifactsView() {
  const artifacts = useArtifacts();
  const searchParams = useSearchParams();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [selected, setSelected] = useState<Artifact | null>(null);
  const [downloading, setDownloading] = useState(false);
  const config = useQuery({ queryKey: ["dashboard-config"], queryFn: async () => { const response = await fetch("/api/dashboard/config"); if (!response.ok) throw new Error("Config unavailable"); return response.json() as Promise<DashboardConfig>; }, staleTime: 300_000 });
  const usage = useMemo(() => (artifacts.data ?? []).reduce((sum, artifact) => sum + artifact.size_bytes, 0), [artifacts.data]);
  const quota = config.data?.artifact.quotaBytes;
  const ready = artifacts.data?.filter((artifact) => artifact.status === "ready").length ?? 0;
  const failed = artifacts.data?.filter((artifact) => artifact.status === "failed").length ?? 0;

  useEffect(() => {
    const id = Number(searchParams.get("artifact"));
    if (id) { const artifact = artifacts.data?.find((item) => item.id === id); if (artifact) setSelected(artifact); }
  }, [searchParams, artifacts.data]);

  async function download(artifact: Artifact) {
    setDownloading(true);
    try {
      const result = await apiFetch<ArtifactDownload>(`/v1/artifacts/${artifact.id}/download`);
      const urls = result.files.map((file) => (file as { url?: string }).url).filter(Boolean) as string[];
      urls.forEach((url) => window.open(url, "_blank", "noopener,noreferrer"));
      toast.success("Signed download opened", { description: `Expires in ${Math.round(result.expires_in / 60)} minutes.` });
    } catch (error) { toast.error("Download failed", { description: errorMessageOf(error) }); }
    finally { setDownloading(false); }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Platform" title="Artifacts" description="Verified model files and bundles in S3-compatible object storage. Uploads go directly to storage; the control plane verifies every byte before marking an artifact ready." actions={<Button size="sm" onClick={() => setUploadOpen(true)}><UploadCloud />Upload artifact</Button>} />
      {artifacts.isError ? <ErrorState error={artifacts.error} onRetry={() => artifacts.refetch()} /> : (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Storage used" value={formatBytes(usage)} detail={quota ? `${formatPercent(usage / quota)} of ${formatBytes(quota)} quota` : "Quota not exposed"} icon={HardDrive} loading={artifacts.isLoading} />
            <MetricCard label="Ready artifacts" value={String(ready)} detail="Verified and downloadable" icon={ShieldCheck} loading={artifacts.isLoading} />
            <MetricCard label="Total artifacts" value={String(artifacts.data?.length ?? 0)} detail="Single files and bundles" icon={Database} loading={artifacts.isLoading} />
            <MetricCard label="Failed" value={String(failed)} detail="Retained for inspection" icon={Database} loading={artifacts.isLoading} />
          </section>
          {quota ? <div className="rounded-lg border bg-card p-4"><div className="flex items-center justify-between text-2xs text-muted-foreground"><span>Storage quota consumption</span><span>{formatBytes(usage)} / {formatBytes(quota)}</span></div><div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"><div className={`h-full rounded-full ${usage / quota > 0.9 ? "bg-destructive" : "bg-primary"}`} style={{ width: `${Math.min(100, (usage / quota) * 100)}%` }} /></div></div> : null}
          {artifacts.isLoading ? <div className="space-y-2"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div> : artifacts.data?.length ? <ArtifactsTable artifacts={artifacts.data} onOpen={setSelected} /> : <EmptyState icon={Database} title="No artifacts uploaded" description="Upload a GGUF or other model file. The dashboard hashes it locally, uses a presigned upload, and waits for server-side verification." action={<Button size="sm" onClick={() => setUploadOpen(true)}><UploadCloud />Upload artifact</Button>} />}
        </>
      )}
      <ArtifactUploader open={uploadOpen} onOpenChange={setUploadOpen} />
      <Dialog open={!!selected} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-h-[88vh] max-w-2xl overflow-y-auto">
          {selected ? <>
            <DialogHeader><div className="flex items-center gap-2"><DialogTitle>{selected.name}</DialogTitle><StatusBadge status={selected.status} /></div><DialogDescription>Artifact #{selected.id} · {selected.kind} · {selected.artifact_format}</DialogDescription></DialogHeader>
            <div className="grid grid-cols-2 gap-3 rounded-md border p-3 text-xs"><div><div className="text-2xs text-muted-foreground">Size</div><div className="mt-1 font-medium">{formatBytes(selected.size_bytes)}</div></div><div><div className="text-2xs text-muted-foreground">Created</div><div className="mt-1 font-medium">{formatDate(selected.created_at)}</div></div><div className="col-span-2"><div className="text-2xs text-muted-foreground">SHA-256</div><div className="mt-1 flex items-center gap-1"><span className="mono min-w-0 truncate text-[10px]">{selected.sha256 ?? "—"}</span>{selected.sha256 ? <CopyButton value={selected.sha256} label="" /> : null}</div></div></div>
            {selected.failure_reason ? <div role="alert" className="rounded-md border border-destructive/25 bg-destructive/5 p-3 text-xs"><div className="font-medium text-destructive">Failure reason</div><p className="mt-1 text-muted-foreground">{selected.failure_reason}</p></div> : null}
            <div><div className="mb-2 text-xs font-medium">Manifest</div><div className="divide-y rounded-md border">{selected.manifest.map((entry) => { const file = entry as { path?: string; size_bytes?: number; sha256?: string }; return <div key={file.path} className="flex items-center justify-between gap-3 px-3 py-2"><div className="min-w-0"><div className="truncate text-xs">{file.path}</div><div className="mono mt-0.5 text-[9px] text-muted-foreground">{file.sha256 ? truncateMiddle(file.sha256, 16, 8) : ""}</div></div><span className="shrink-0 text-2xs text-muted-foreground">{formatBytes(file.size_bytes)}</span></div>; })}</div></div>
            <div className="flex justify-end gap-2"><Button variant="outline" size="sm" onClick={() => download(selected)} loading={downloading} disabled={selected.status !== "ready"}><Download />Get signed download</Button></div>
          </> : null}
        </DialogContent>
      </Dialog>
    </div>
  );
}
