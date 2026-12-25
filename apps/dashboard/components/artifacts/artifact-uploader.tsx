"use client";
import { useRef, useState } from "react";
import { UploadCloud, X, RotateCcw, CheckCircle2, FileUp, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessageOf } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";
import { uploadArtifact, type UploadProgress } from "@/lib/upload";
import { cn, formatBytes } from "@/lib/utils";
import type { Artifact } from "@/lib/types";

export function ArtifactUploader({ open, onOpenChange, onUploaded }: { open: boolean; onOpenChange: (open: boolean) => void; onUploaded?: (artifact: Artifact) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [name, setName] = useState("");
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  const [dragging, setDragging] = useState(false);
  const [running, setRunning] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  const busy = running || progress?.phase === "verifying" || progress?.phase === "hashing" || progress?.phase === "uploading";

  function choose(next: FileList | null) {
    if (!next?.length) return;
    const selected = Array.from(next);
    setFiles(selected);
    if (!name) setName(selected.length === 1 ? selected[0].name : `${selected.length}-file-bundle`);
    if (!busy) setProgress(null);
  }
  async function start() {
    if (!files.length) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setRunning(true); setProgress({ phase: "hashing", percent: 0, detail: "Preparing local checksum" });
    try {
      const artifact = await uploadArtifact(files, name || files[0].name, setProgress, controller.signal);
      await queryClient.invalidateQueries({ queryKey: queryKeys.artifacts });
      toast.success("Artifact ready", { description: `${artifact.name} passed server-side verification.` });
      onUploaded?.(artifact);
      setFiles([]); setName("");
      window.setTimeout(() => { onOpenChange(false); setProgress(null); }, 900);
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        toast.error("Upload failed", { description: errorMessageOf(error) });
      }
    } finally { setRunning(false); controllerRef.current = null; }
  }
  function cancel() { controllerRef.current?.abort(); }
  function reset() { setFiles([]); setName(""); setProgress(null); }

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!busy) onOpenChange(next); }}>
      <DialogContent className="max-w-2xl">
        <DialogHeader><DialogTitle>Upload artifact</DialogTitle><DialogDescription>Files are hashed locally, uploaded directly to object storage with presigned URLs, then verified by the control plane. No file bytes pass through this dashboard.</DialogDescription></DialogHeader>
        {!progress || progress.phase === "failed" || progress.phase === "cancelled" ? (
          <div className="space-y-4">
            <div
              role="button" tabIndex={0}
              onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") inputRef.current?.click(); }}
              onClick={() => inputRef.current?.click()}
              onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files); }}
              className={cn("flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed px-6 py-10 text-center transition-colors", dragging ? "border-primary bg-primary/5" : "border-border bg-muted/20 hover:border-primary/50 hover:bg-muted/40")}
            >
              <UploadCloud className="mb-3 size-6 text-muted-foreground" aria-hidden />
              <div className="text-sm font-medium">Drop model files here</div>
              <div className="mt-1 text-xs text-muted-foreground">or click to browse · single files and bundles · large GGUF files supported</div>
              <input ref={inputRef} type="file" multiple className="hidden" onChange={(event) => choose(event.target.files)} aria-label="Choose artifact files" />
            </div>
            {files.length ? <div className="space-y-2">{files.map((file) => <div key={`${file.name}-${file.size}`} className="flex items-center justify-between rounded-md border px-3 py-2"><div className="flex min-w-0 items-center gap-2"><FileUp className="size-4 shrink-0 text-muted-foreground" /><div className="min-w-0"><div className="truncate text-xs font-medium">{file.name}</div><div className="text-2xs text-muted-foreground">{formatBytes(file.size)}</div></div></div><button onClick={() => setFiles((current) => current.filter((item) => item !== file))} className="rounded p-1 text-muted-foreground hover:bg-muted" aria-label={`Remove ${file.name}`}><X className="size-3.5" /></button></div>)}</div> : null}
            <div className="space-y-1.5"><Label htmlFor="artifact-name">Artifact name</Label><Input id="artifact-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="model.gguf" /></div>
            {progress?.phase === "failed" || progress?.phase === "cancelled" ? <div role="alert" className="rounded-md border border-destructive/25 bg-destructive/5 p-3 text-xs"><div className="font-medium">{progress.phase === "cancelled" ? "Upload cancelled" : "Upload failed"}</div><div className="mt-0.5 text-2xs text-muted-foreground">{progress.error}</div></div> : null}
            <div className="flex items-center justify-between gap-2"><div className="flex items-center gap-1.5 text-2xs text-muted-foreground"><ShieldCheck className="size-3.5" />SHA-256 verified before commit</div><div className="flex gap-2">{progress?.phase === "failed" ? <Button variant="outline" size="sm" onClick={reset}><RotateCcw />Choose again</Button> : null}<Button size="sm" onClick={start} disabled={!files.length || !name.trim()}>{progress?.phase === "cancelled" ? "Retry upload" : "Upload and verify"}</Button></div></div>
          </div>
        ) : (
          <div className="space-y-5 py-2">
            <div className="flex items-start gap-3">
              <span className="grid size-9 place-items-center rounded-md border bg-muted/40">{progress.phase === "complete" ? <CheckCircle2 className="size-5 text-success" /> : <UploadCloud className="size-5 text-primary" />}</span>
              <div className="min-w-0 flex-1"><div className="flex items-center justify-between gap-3"><span className="text-sm font-medium">{progress.phase === "complete" ? "Verification complete" : progress.phase === "verifying" ? "Verifying artifact" : "Uploading artifact"}</span><span className="mono text-xs tabular-nums text-muted-foreground">{progress.percent}%</span></div><p className="mt-1 text-xs text-muted-foreground">{progress.detail}</p></div>
            </div>
            <div role="progressbar" aria-valuenow={progress.percent} aria-valuemin={0} aria-valuemax={100} className="h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary transition-[width] duration-300" style={{ width: `${progress.percent}%` }} /></div>
            <div className="flex items-center justify-between"><div className="text-2xs text-muted-foreground">{progress.artifactId ? `Artifact #${progress.artifactId}` : "Creating upload session"}</div>{busy && progress.phase !== "verifying" ? <Button variant="outline" size="sm" onClick={cancel}><X />Cancel upload</Button> : null}</div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
