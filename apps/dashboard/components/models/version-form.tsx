"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { queryKeys, useArtifacts } from "@/lib/api/hooks";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import type { ModelVersion } from "@/lib/types";
import { formatBytes } from "@/lib/utils";

const schema = z.object({
  version: z.string().min(1).max(64).regex(/^[A-Za-z0-9][A-Za-z0-9._-]*$/, "Use letters, numbers, dots, underscores, or hyphens"),
  runtime: z.enum(["sklearn", "vllm"]),
  source: z.enum(["artifact", "external"]),
  artifact_id: z.string().optional(),
  artifact_uri: z.string().optional(),
  runtime_config: z.string().optional(),
}).superRefine((values, context) => {
  if (values.source === "artifact" && !values.artifact_id) context.addIssue({ code: z.ZodIssueCode.custom, path: ["artifact_id"], message: "Select a ready artifact" });
  if (values.source === "external" && !values.artifact_uri) context.addIssue({ code: z.ZodIssueCode.custom, path: ["artifact_uri"], message: "An external artifact URI is required" });
  if (values.runtime_config) {
    try { const parsed = JSON.parse(values.runtime_config); if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") throw new Error(); } catch { context.addIssue({ code: z.ZodIssueCode.custom, path: ["runtime_config"], message: "Enter a JSON object" }); }
  }
});
type FormValues = z.infer<typeof schema>;

export function VersionForm({ slug, onCreated }: { slug: string; onCreated?: () => void }) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const artifacts = useArtifacts();
  const readyArtifacts = (artifacts.data ?? []).filter((artifact) => artifact.status === "ready" && artifact.kind === "single");
  const queryClient = useQueryClient();
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { version: "", runtime: "vllm", source: "artifact", artifact_id: "", artifact_uri: "", runtime_config: "{}" } });
  const source = form.watch("source");
  async function onSubmit(values: FormValues) {
    setSubmitting(true);
    try {
      const payload = {
        version: values.version,
        runtime: values.runtime,
        artifact_id: values.source === "artifact" ? Number(values.artifact_id) : undefined,
        artifact_uri: values.source === "external" ? values.artifact_uri : undefined,
        runtime_config: values.runtime_config ? JSON.parse(values.runtime_config) : {},
      };
      const version = await apiFetch<ModelVersion>(`/v1/models/${encodeURIComponent(slug)}/versions`, { method: "POST", body: JSON.stringify(payload) });
      await queryClient.invalidateQueries({ queryKey: queryKeys.versions(slug) });
      await queryClient.invalidateQueries({ queryKey: queryKeys.model(slug) });
      toast.success("Version registered", { description: `${version.version} is immutable and ready for deployment.` });
      form.reset(); setOpen(false); onCreated?.();
    } catch (error) { toast.error("Version registration failed", { description: errorMessageOf(error) }); }
    finally { setSubmitting(false); }
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button size="sm"><Plus />Register version</Button></DialogTrigger>
      <DialogContent className="max-w-xl">
        <DialogHeader><DialogTitle>Register immutable version</DialogTitle><DialogDescription>Back the version with a verified artifact so format, checksum, and size are inherited. Versions cannot be changed after creation.</DialogDescription></DialogHeader>
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5"><Label htmlFor="version">Version</Label><Input id="version" placeholder="1.0.0" {...form.register("version")} />{form.formState.errors.version ? <p className="text-2xs text-destructive">{form.formState.errors.version.message}</p> : null}</div>
            <div className="space-y-1.5"><Label>Registry runtime hint</Label><Select value={form.watch("runtime")} onValueChange={(value) => form.setValue("runtime", value as FormValues["runtime"])}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent><SelectItem value="vllm">vLLM</SelectItem><SelectItem value="sklearn">scikit-learn</SelectItem></SelectContent></Select></div>
          </div>
          <div className="space-y-1.5"><Label>Artifact source</Label><div className="grid grid-cols-2 gap-2">{(["artifact", "external"] as const).map((value) => <button key={value} type="button" onClick={() => form.setValue("source", value)} className={`rounded-md border px-3 py-2 text-left text-xs ${source === value ? "border-primary bg-primary/5 text-foreground" : "text-muted-foreground hover:bg-muted/40"}`}><div className="font-medium">{value === "artifact" ? "Managed artifact" : "External URI"}</div><div className="mt-0.5 text-2xs text-muted-foreground">{value === "artifact" ? "Verified checksum and size" : "Unverified external reference"}</div></button>)}</div></div>
          {source === "artifact" ? <div className="space-y-1.5"><Label>Ready artifact</Label><Select value={form.watch("artifact_id")} onValueChange={(value) => form.setValue("artifact_id", value, { shouldValidate: true })}><SelectTrigger><SelectValue placeholder={readyArtifacts.length ? "Select a verified artifact" : "No ready artifacts"} /></SelectTrigger><SelectContent>{readyArtifacts.map((artifact) => <SelectItem key={artifact.id} value={String(artifact.id)}>{artifact.name} · {artifact.artifact_format} · {formatBytes(artifact.size_bytes)}</SelectItem>)}</SelectContent></Select>{form.formState.errors.artifact_id ? <p className="text-2xs text-destructive">{form.formState.errors.artifact_id.message}</p> : null}</div> : <div className="space-y-1.5"><Label htmlFor="artifact-uri">Artifact URI</Label><Input id="artifact-uri" placeholder="s3://bucket/path/model.gguf" {...form.register("artifact_uri")} />{form.formState.errors.artifact_uri ? <p className="text-2xs text-destructive">{form.formState.errors.artifact_uri.message}</p> : null}</div>}
          <div className="space-y-1.5"><Label htmlFor="runtime-config">Runtime config <span className="font-normal text-muted-foreground">(JSON)</span></Label><Textarea id="runtime-config" className="mono min-h-24 text-xs" {...form.register("runtime_config")} />{form.formState.errors.runtime_config ? <p className="text-2xs text-destructive">{form.formState.errors.runtime_config.message}</p> : null}</div>
          <DialogFooter><DialogClose asChild><Button type="button" variant="outline">Cancel</Button></DialogClose><Button type="submit" loading={submitting} disabled={source === "artifact" && !readyArtifacts.length}>Register version</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
