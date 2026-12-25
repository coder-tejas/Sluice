"use client";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTheme } from "next-themes";
import { Check, ExternalLink, Keyboard, Monitor, Moon, ShieldCheck, Sun } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useHealth } from "@/lib/api/hooks";
import { publicConfig } from "@/lib/env";
import { formatBytes } from "@/lib/utils";

type Config = { environment: string; artifact: { quotaBytes: number; multipartThresholdBytes: number; partSizeBytes: number }; links: { grafana: string; prometheusConfigured: boolean } };
export function SettingsView() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const health = useHealth();
  const config = useQuery({ queryKey: ["dashboard-config"], queryFn: async () => { const response = await fetch("/api/dashboard/config"); if (!response.ok) throw new Error("Config unavailable"); return response.json() as Promise<Config>; }, staleTime: 300_000 });
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Administration" title="Settings" description="Browser preferences and read-only runtime configuration. Service credentials stay server-side." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardHeader><CardTitle>Appearance</CardTitle><CardDescription>Choose a theme for this browser.</CardDescription></CardHeader><CardContent className="grid grid-cols-3 gap-2">{[{ value: "light", label: "Light", icon: Sun }, { value: "dark", label: "Dark", icon: Moon }, { value: "system", label: "System", icon: Monitor }].map((option) => { const Icon = option.icon; return <button key={option.value} onClick={() => setTheme(option.value)} className={`relative flex flex-col items-center gap-2 rounded-md border p-4 text-xs transition-colors ${mounted && theme === option.value ? "border-primary bg-primary/5 text-foreground" : "text-muted-foreground hover:bg-muted/40"}`}>{mounted && theme === option.value ? <Check className="absolute right-2 top-2 size-3 text-primary" /> : null}<Icon className="size-5" />{option.label}</button>; })}</CardContent></Card>
        <Card><CardHeader><CardTitle>Workspace</CardTitle><CardDescription>Identity and service reachability.</CardDescription></CardHeader><CardContent className="space-y-3 text-xs"><Row label="Environment"><Badge variant="outline">{config.data?.environment ?? publicConfig.environment}</Badge></Row><Row label="Control plane"><Badge variant={health.isSuccess ? "success" : health.isError ? "danger" : "warning"}>{health.isSuccess ? "Connected" : health.isError ? "Unreachable" : "Checking"}</Badge></Row><Row label="Prometheus"><Badge variant={config.data?.links.prometheusConfigured ? "success" : "outline"}>{config.data?.links.prometheusConfigured ? "Configured" : "Not configured"}</Badge></Row><Row label="Grafana">{config.data?.links.grafana ? <a href={config.data.links.grafana} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">Open<ExternalLink className="size-3" /></a> : <span className="text-muted-foreground">Not configured</span>}</Row></CardContent></Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardHeader><CardTitle>Artifact upload limits</CardTitle><CardDescription>Configured by the API and shared with the browser through a read-only endpoint.</CardDescription></CardHeader><CardContent className="space-y-3 text-xs">{config.isLoading ? <div className="text-muted-foreground">Loading configuration…</div> : config.data ? <><Row label="Storage quota"><span className="mono">{formatBytes(config.data.artifact.quotaBytes)}</span></Row><Row label="Multipart threshold"><span className="mono">{formatBytes(config.data.artifact.multipartThresholdBytes)}</span></Row><Row label="Part size"><span className="mono">{formatBytes(config.data.artifact.partSizeBytes)}</span></Row></> : <div className="text-destructive">Configuration endpoint unavailable.</div>}</CardContent></Card>
        <Card><CardHeader><CardTitle>Keyboard shortcuts</CardTitle><CardDescription>Navigate without leaving the keyboard.</CardDescription></CardHeader><CardContent className="space-y-2 text-xs">{[[ "⌘ K", "Open command palette"], ["/", "Search resources"], ["G then O", "Go to overview"], ["G then M", "Go to models"], ["G then D", "Go to deployments"], ["G then P", "Go to playground"], ["Esc", "Close dialogs"]].map(([key, action]) => <div key={key} className="flex items-center justify-between"><span className="text-muted-foreground">{action}</span><kbd className="mono rounded border bg-muted/40 px-1.5 py-0.5 text-[10px]">{key}</kbd></div>)}</CardContent></Card>
      </div>
      <Card><CardHeader><CardTitle className="flex items-center gap-2"><ShieldCheck className="size-4" />Security posture</CardTitle><CardDescription>What the dashboard does with credentials and URLs.</CardDescription></CardHeader><CardContent className="grid gap-3 text-xs sm:grid-cols-3"><div className="rounded-md border p-3"><div className="font-medium">API keys</div><p className="mt-1 text-2xs leading-5 text-muted-foreground">Stored as a hash by the control plane. Dashboard shows a newly created secret once and keeps a playground key only in sessionStorage.</p></div><div className="rounded-md border p-3"><div className="font-medium">Presigned URLs</div><p className="mt-1 text-2xs leading-5 text-muted-foreground">Used directly for upload/download and never written to logs. URLs are short-lived bearer credentials.</p></div><div className="rounded-md border p-3"><div className="font-medium">Service endpoints</div><p className="mt-1 text-2xs leading-5 text-muted-foreground">Control-plane, router, and Prometheus URLs are server-only variables. Browser traffic goes through same-origin route handlers.</p></div></CardContent></Card>
      <Card><CardHeader><CardTitle className="flex items-center gap-2"><Keyboard className="size-4" />About this dashboard</CardTitle><CardDescription>Frontend architecture and source.</CardDescription></CardHeader><CardContent className="flex flex-wrap gap-2"><Button asChild variant="outline" size="sm"><a href="https://nextjs.org" target="_blank" rel="noreferrer">Next.js App Router<ExternalLink /></a></Button><Button asChild variant="outline" size="sm"><a href="https://tanstack.com/query" target="_blank" rel="noreferrer">TanStack Query<ExternalLink /></a></Button><Button asChild variant="outline" size="sm"><a href="https://ui.shadcn.com" target="_blank" rel="noreferrer">shadcn/ui patterns<ExternalLink /></a></Button><Button asChild variant="outline" size="sm"><a href="https://www.radix-ui.com" target="_blank" rel="noreferrer">Radix UI<ExternalLink /></a></Button></CardContent></Card>
    </div>
  );
}
function Row({ label, children }: { label: string; children: React.ReactNode }) { return <div className="flex items-center justify-between gap-3 border-b pb-2 last:border-0 last:pb-0"><span className="text-muted-foreground">{label}</span>{children}</div>; }
