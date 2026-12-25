import Link from "next/link";
import { ArrowLeft, ArrowUpRight, Cable, CheckCircle2 } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { LucideIcon } from "lucide-react";
export function PlannedModule({ title, description, icon: Icon, apis }: { title: string; description: string; icon: LucideIcon; apis: string[] }) {
  return (
    <div className="space-y-6">
      <div><Link href="/" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"><ArrowLeft className="size-3" />Overview</Link></div>
      <PageHeader eyebrow="Planned module" title={title} description={description} actions={<Badge variant="warning">Not implemented</Badge>} />
      <div className="grid gap-4 lg:grid-cols-[1.1fr_.9fr]">
        <Card><CardHeader><CardTitle className="flex items-center gap-2"><Icon className="size-4 text-primary" />Design boundary</CardTitle><CardDescription>No workflow, dataset, or model training is simulated in this view.</CardDescription></CardHeader><CardContent className="space-y-3 text-xs text-muted-foreground"><p>Sluice&apos;s current backend exposes registry, artifacts, deployments, inference, usage accounting, API keys, and metrics. This module has no corresponding service contract yet, so the navigation entry is a deliberate extension point rather than a functional page.</p><div className="rounded-md border p-3"><div className="font-medium text-foreground">What exists today</div><ul className="mt-2 space-y-1.5">{["Typed control-plane API and OpenAPI schema", "Model versions backed by verified artifacts", "OpenAI-compatible chat and embedding routing", "Usage accounting and Prometheus signals"].map((item) => <li key={item} className="flex items-center gap-2"><CheckCircle2 className="size-3.5 text-success" />{item}</li>)}</ul></div></CardContent></Card>
        <Card><CardHeader><CardTitle className="flex items-center gap-2"><Cable className="size-4" />Required backend contract</CardTitle><CardDescription>Endpoints and resources needed before enabling this page.</CardDescription></CardHeader><CardContent><ul className="divide-y rounded-md border">{apis.map((api) => <li key={api} className="flex items-center justify-between px-3 py-2.5 text-xs"><span>{api}</span><Badge variant="outline">planned</Badge></li>)}</ul><Button asChild variant="outline" size="sm" className="mt-4"><Link href="/docs">Read API capability matrix<ArrowUpRight /></Link></Button></CardContent></Card>
      </div>
      <Card><CardHeader><CardTitle>Integration requirements</CardTitle><CardDescription>How to add this module without inventing client-side state.</CardDescription></CardHeader><CardContent><ol className="list-decimal space-y-2 pl-5 text-xs text-muted-foreground"><li>Add first-class resources and lifecycle states to the control plane.</li><li>Publish typed OpenAPI schemas and persist authoritative state in PostgreSQL.</li><li>Implement server-side authorization, quotas, and audit behavior.</li><li>Generate TypeScript contracts and replace this placeholder with server-driven views.</li><li>Add integration tests against the real service before enabling the navigation entry.</li></ol></CardContent></Card>
    </div>
  );
}
