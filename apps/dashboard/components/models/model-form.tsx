"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { useQueryClient } from "@tanstack/react-query";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { Model } from "@/lib/types";

const modelTypes = ["llm","slm","embedding","reranking","vision","object_detection","segmentation","image_generation","audio_generation","speech_recognition","text_to_speech","multimodal","time_series","classification","regression","recommendation","traditional_ml","custom"] as const;
const schema = z.object({
  name: z.string().min(1, "Name is required").max(128),
  slug: z.string().max(128).regex(/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/, "Use lowercase letters, numbers, and hyphens").optional().or(z.literal("")),
  description: z.string().max(4096).optional(),
  model_type: z.enum(modelTypes),
});
type FormValues = z.infer<typeof schema>;
export function ModelForm({ onCreated }: { onCreated?: (model: Model) => void }) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const queryClient = useQueryClient();
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", slug: "", description: "", model_type: "llm" } });
  async function onSubmit(values: FormValues) {
    setSubmitting(true);
    try {
      const payload = { ...values, slug: values.slug || undefined, description: values.description || undefined };
      const model = await apiFetch<Model>("/v1/models", { method: "POST", body: JSON.stringify(payload) });
      await queryClient.invalidateQueries({ queryKey: queryKeys.models });
      toast.success("Model registered", { description: `${model.name} is now in the registry.` });
      form.reset(); setOpen(false); onCreated?.(model);
    } catch (error) { toast.error("Registration failed", { description: errorMessageOf(error) }); }
    finally { setSubmitting(false); }
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button size="sm"><Plus />Register model</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>Register a model</DialogTitle><DialogDescription>Create a registry entry, then add an immutable version backed by an artifact.</DialogDescription></DialogHeader>
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5"><Label htmlFor="model-name">Name</Label><Input id="model-name" placeholder="Qwen 2.5 0.5B" {...form.register("name")} aria-invalid={!!form.formState.errors.name} />{form.formState.errors.name ? <p className="text-2xs text-destructive">{form.formState.errors.name.message}</p> : null}</div>
            <div className="space-y-1.5"><Label htmlFor="model-slug">Slug <span className="font-normal text-muted-foreground">(optional)</span></Label><Input id="model-slug" placeholder="qwen-2-5-0-5b" {...form.register("slug")} aria-invalid={!!form.formState.errors.slug} />{form.formState.errors.slug ? <p className="text-2xs text-destructive">{form.formState.errors.slug.message}</p> : null}</div>
          </div>
          <div className="space-y-1.5"><Label>Model type</Label><Select value={form.watch("model_type")} onValueChange={(value) => form.setValue("model_type", value as FormValues["model_type"], { shouldValidate: true })}><SelectTrigger><SelectValue /></SelectTrigger><SelectContent>{modelTypes.map((type) => <SelectItem key={type} value={type}>{type.replaceAll("_", " ")}</SelectItem>)}</SelectContent></Select></div>
          <div className="space-y-1.5"><Label htmlFor="model-description">Description <span className="font-normal text-muted-foreground">(optional)</span></Label><Textarea id="model-description" placeholder="What this model does and where it is used." {...form.register("description")} /></div>
          <DialogFooter><DialogClose asChild><Button type="button" variant="outline">Cancel</Button></DialogClose><Button type="submit" loading={submitting}>Register model</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
