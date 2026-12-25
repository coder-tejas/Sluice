"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { queryKeys, useModels, useRuntimes } from "@/lib/api/hooks";
import type { Deployment, ModelVersion } from "@/lib/types";
import { formatDate } from "@/lib/utils";

const schema = z.object({
  name: z.string().min(1, "Name is required").max(128),
  model: z.string().min(1, "Select a model"),
  model_version_id: z.string().min(1, "Select a version"),
  runtime: z.string().min(1),
  worker_endpoint: z.string().min(1, "Worker endpoint is required").max(512).refine((value) => { try { const url = new URL(value); return ["http:", "https:"].includes(url.protocol); } catch { return false; } }, "Enter an http(s) URL"),
  runtime_config: z.string().optional(),
}).superRefine((values, context) => {
  if (values.runtime_config) { try { const parsed = JSON.parse(values.runtime_config); if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error(); } catch { context.addIssue({ code: z.ZodIssueCode.custom, path: ["runtime_config"], message: "Enter a JSON object" }); } }
});
type FormValues = z.infer<typeof schema>;
export function DeploymentForm({ onCreated }: { onCreated?: (deployment: Deployment) => void }) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const queryClient = useQueryClient();
  const models = useModels();
  const runtimes = useRuntimes();
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", model: "", model_version_id: "", runtime: "llama_cpp_external", worker_endpoint: "http://llama-server:8080", runtime_config: '{\n  "upstream_model": "qwen2.5-0.5b-instruct"\n}' } });
  const selectedModel = form.watch("model");
  const versions = useQuery({ queryKey: ["models", selectedModel, "versions"], queryFn: () => apiFetch<ModelVersion[]>(`/v1/models/${encodeURIComponent(selectedModel)}/versions?limit=500`), enabled: Boolean(selectedModel) });
  const deploymentRuntimes = (runtimes.data ?? []).filter((runtime) => runtime.name === "llama_cpp_external");
  async function onSubmit(values: FormValues) {
    setSubmitting(true);
    try {
      const payload = { name: values.name, model_version_id: Number(values.model_version_id), runtime: values.runtime, worker_endpoint: values.worker_endpoint, runtime_config: values.runtime_config ? JSON.parse(values.runtime_config) : {} };
      const deployment = await apiFetch<Deployment>("/v1/deployments", { method: "POST", body: JSON.stringify(payload) });
      await queryClient.invalidateQueries({ queryKey: queryKeys.deployments });
      toast.success("Deployment created", { description: "Start it when the worker endpoint is reachable." });
      form.reset(); setOpen(false); onCreated?.(deployment);
    } catch (error) { toast.error("Deployment creation failed", { description: errorMessageOf(error) }); }
    finally { setSubmitting(false); }
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button size="sm"><Plus />New deployment</Button></DialogTrigger>
      <DialogContent className="max-w-xl">
        <DialogHeader><DialogTitle>Create deployment</DialogTitle><DialogDescription>Attach an immutable model version to a running inference worker. Sluice probes the endpoint during start.</DialogDescription></DialogHeader>
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
          <div className="space-y-1.5"><Label htmlFor="deployment-name">Deployment name</Label><Input id="deployment-name" placeholder="qwen-production-a" {...form.register("name")} />{form.formState.errors.name ? <p className="text-2xs text-destructive">{form.formState.errors.name.message}</p> : null}</div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5"><Label>Model</Label><Select value={form.watch("model")} onValueChange={(value) => { form.setValue("model", value); form.setValue("model_version_id", ""); }}><SelectTrigger><SelectValue placeholder="Select model" /></SelectTrigger><SelectContent>{models.data?.map((model) => <SelectItem key={model.slug} value={model.slug}>{model.name}</SelectItem>)}</SelectContent></Select>{form.formState.errors.model ? <p className="text-2xs text-destructive">{form.formState.errors.model.message}</p> : null}</div>
            <div className="space-y-1.5"><Label>Version</Label><Select value={form.watch("model_version_id")} onValueChange={(value) => form.setValue("model_version_id", value, { shouldValidate: true })} disabled={!selectedModel}><SelectTrigger><SelectValue placeholder={selectedModel ? "Select version" : "Select a model first"} /></SelectTrigger><SelectContent>{versions.data?.map((version) => <SelectItem key={version.id} value={String(version.id)}>{version.version} · {version.artifact_format} · {formatDate(version.created_at)}</SelectItem>)}</SelectContent></Select>{form.formState.errors.model_version_id ? <p className="text-2xs text-destructive">{form.formState.errors.model_version_id.message}</p> : null}</div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5"><Label>Runtime</Label><Select value={form.watch("runtime")} onValueChange={(value) => form.setValue("runtime", value)}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent>{deploymentRuntimes.length ? deploymentRuntimes.map((runtime) => <SelectItem key={runtime.name} value={runtime.name}>{runtime.name}</SelectItem>) : <SelectItem value="llama_cpp_external">llama_cpp_external</SelectItem>}</SelectContent></Select></div>
            <div className="space-y-1.5"><Label htmlFor="worker-endpoint">Worker endpoint</Label><Input id="worker-endpoint" placeholder="http://worker:8080" {...form.register("worker_endpoint")} />{form.formState.errors.worker_endpoint ? <p className="text-2xs text-destructive">{form.formState.errors.worker_endpoint.message}</p> : null}</div>
          </div>
          <div className="space-y-1.5"><Label htmlFor="deployment-config">Runtime config <span className="font-normal text-muted-foreground">(JSON)</span></Label><Textarea id="deployment-config" className="mono min-h-24 text-xs" {...form.register("runtime_config")} /><p className="text-2xs text-muted-foreground">Set upstream_model to the model alias served by the worker. Capabilities may include chat and embeddings.</p>{form.formState.errors.runtime_config ? <p className="text-2xs text-destructive">{form.formState.errors.runtime_config.message}</p> : null}</div>
          <DialogFooter><DialogClose asChild><Button type="button" variant="outline">Cancel</Button></DialogClose><Button type="submit" loading={submitting}>Create deployment</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
