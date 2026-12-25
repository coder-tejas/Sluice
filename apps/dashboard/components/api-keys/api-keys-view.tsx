"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { KeyRound, Plus, ShieldAlert, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState } from "@/components/shared/error-state";
import { EmptyState } from "@/components/shared/empty-state";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { CopyButton } from "@/components/shared/copy-button";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/lib/api/hooks";
import { formatDate } from "@/lib/utils";
import type { ApiKeyCreated } from "@/lib/types";
const schema = z.object({ name: z.string().min(1, "Name is required").max(128) });
type FormValues = z.infer<typeof schema>;
export function ApiKeysView() {
  const keys = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "" } });
  async function create(values: FormValues) {
    try {
      const result = await createKey.mutateAsync(values.name);
      setCreated(result); setOpen(false); form.reset();
    } catch { /* surfaced by mutation state */ }
  }
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Administration" title="API keys" description="Keys authenticate OpenAI-compatible router requests. Sluice stores only a SHA-256 hash and a display prefix; the raw secret is returned once at creation." actions={<Dialog open={open} onOpenChange={(next) => { setOpen(next); if (!next) form.reset(); }}><DialogTrigger asChild><Button size="sm"><Plus />Create key</Button></DialogTrigger><DialogContent><DialogHeader><DialogTitle>Create an API key</DialogTitle><DialogDescription>Name the workload or environment that will use this key.</DialogDescription></DialogHeader><form onSubmit={form.handleSubmit(create)} className="space-y-4"><div className="space-y-1.5"><Label htmlFor="key-name">Key name</Label><Input id="key-name" placeholder="production-router" autoFocus {...form.register("name")} />{form.formState.errors.name ? <p className="text-2xs text-destructive">{form.formState.errors.name.message}</p> : null}</div>{createKey.isError ? <p role="alert" className="text-2xs text-destructive">{createKey.error.message}</p> : null}<DialogFooter><DialogClose asChild><Button type="button" variant="outline">Cancel</Button></DialogClose><Button type="submit" loading={createKey.isPending}>Create key</Button></DialogFooter></form></DialogContent></Dialog>} />
      <div className="flex items-start gap-2 rounded-md border border-info/25 bg-info/5 p-3 text-xs"><ShieldAlert className="mt-0.5 size-4 shrink-0 text-info" /><div><div className="font-medium">Secret handling</div><p className="mt-0.5 text-2xs leading-5 text-muted-foreground">Existing secrets cannot be revealed. The full key is shown once in this session and never stored in localStorage or logs.</p></div></div>
      {keys.isError ? <ErrorState error={keys.error} onRetry={() => keys.refetch()} /> : keys.isLoading ? <Skeleton className="h-44 w-full" /> : keys.data?.length ? <Card className="overflow-hidden"><Table><TableHeader><TableRow><TableHead>Name</TableHead><TableHead>Prefix</TableHead><TableHead>Status</TableHead><TableHead>Created</TableHead><TableHead>Revoked</TableHead><TableHead /></TableRow></TableHeader><TableBody>{keys.data.map((key) => <TableRow key={key.id}><TableCell className="font-medium">{key.name}</TableCell><TableCell><span className="mono text-[10px]">{key.key_prefix}…</span></TableCell><TableCell><StatusBadge status={key.revoked_at ? "revoked" : "active"} /></TableCell><TableCell className="text-xs text-muted-foreground">{formatDate(key.created_at)}</TableCell><TableCell className="text-xs text-muted-foreground">{formatDate(key.revoked_at)}</TableCell><TableCell><div className="flex justify-end">{!key.revoked_at ? <ConfirmDialog trigger={<Button variant="ghost" size="icon-sm" aria-label={`Revoke ${key.name}`}><Trash2 /></Button>} title="Revoke this API key?" description="Requests using this key will immediately fail verification after the router auth cache refreshes. This cannot be undone." confirmLabel="Revoke key" destructive onConfirm={() => revokeKey.mutate(key.id)} loading={revokeKey.isPending} /> : null}</div></TableCell></TableRow>)}</TableBody></Table></Card> : <EmptyState icon={KeyRound} title="No API keys" description="Create a key before calling the router or using the playground. Keep generated secrets in a secrets manager." action={<Button size="sm" onClick={() => setOpen(true)}><Plus />Create key</Button>} />}
      <Dialog open={!!created} onOpenChange={(next) => { if (!next) setCreated(null); }}>
        <DialogContent><DialogHeader><DialogTitle>API key created</DialogTitle><DialogDescription>Copy this secret now. It will not be shown again and cannot be recovered.</DialogDescription></DialogHeader>{created ? <div className="space-y-3"><div className="rounded-md border border-warning/30 bg-warning/5 p-3"><div className="text-2xs text-muted-foreground">Secret for {created.name}</div><div className="mt-2 flex items-start gap-2"><code className="mono min-w-0 flex-1 break-all rounded bg-background p-2 text-xs">{created.key}</code><CopyButton value={created.key} /></div></div><p className="text-2xs text-muted-foreground">Use it as <code className="mono">Authorization: Bearer &lt;key&gt;</code>. Never commit it or paste it into issue trackers.</p></div> : null}<DialogFooter><Button onClick={() => setCreated(null)}>I stored the key</Button></DialogFooter></DialogContent>
      </Dialog>
    </div>
  );
}
