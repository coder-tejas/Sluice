"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Boxes, Database, Layers3, Search, Sparkles } from "lucide-react";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { useUiStore } from "@/lib/store";
import { useArtifacts, useDeployments, useModels } from "@/lib/api/hooks";
import { allNavItems } from "@/lib/navigation";
import { StatusBadge } from "@/components/shared/status-badge";
import { formatBytes, cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";

type Result = { id: string; label: string; hint: string; href: string; group: string; icon: typeof Search; status?: string };

export function CommandPalette() {
  const router = useRouter();
  const open = useUiStore((state) => state.commandOpen);
  const setOpen = useUiStore((state) => state.setCommandOpen);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const models = useModels();
  const deployments = useDeployments();
  const artifacts = useArtifacts();

  const results = useMemo<Result[]>(() => {
    const term = query.trim().toLowerCase();
    const pages: Result[] = allNavItems.map((item) => ({ id: `page-${item.href}`, label: item.label, hint: item.planned ? "Planned module" : "Navigate", href: item.href, group: "Pages", icon: item.icon }));
    const resources: Result[] = [
      ...(models.data ?? []).map((model) => ({ id: `model-${model.id}`, label: model.name, hint: `${model.model_type} · ${model.slug}`, href: `/models/${model.slug}`, group: "Models", icon: Boxes })),
      ...(deployments.data ?? []).map((deployment) => ({ id: `deployment-${deployment.id}`, label: deployment.name, hint: deployment.runtime, href: `/deployments/${deployment.id}`, group: "Deployments", icon: Layers3, status: deployment.observed_state })),
      ...(artifacts.data ?? []).map((artifact) => ({ id: `artifact-${artifact.id}`, label: artifact.name, hint: `${artifact.artifact_format} · ${formatBytes(artifact.size_bytes)}`, href: `/artifacts?artifact=${artifact.id}`, group: "Artifacts", icon: Database, status: artifact.status })),
    ];
    const all = [...pages, ...resources];
    if (!term) return all.slice(0, 14);
    return all.filter((result) => `${result.label} ${result.hint} ${result.group}`.toLowerCase().includes(term)).slice(0, 20);
  }, [query, models.data, deployments.data, artifacts.data]);

  useEffect(() => { setActive(0); }, [query, open]);
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target?.tagName === "INPUT" || target?.tagName === "TEXTAREA" || target?.isContentEditable;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); setOpen(!open); return; }
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "/") { event.preventDefault(); setOpen(true); inputRef.current?.focus(); }
      if (event.key.toLowerCase() === "g") {
        const next = (nextEvent: KeyboardEvent) => {
          const mapping: Record<string, string> = { o: "/", m: "/models", a: "/artifacts", d: "/deployments", p: "/playground" };
          if (mapping[nextEvent.key.toLowerCase()]) { nextEvent.preventDefault(); router.push(mapping[nextEvent.key.toLowerCase()]); }
          window.removeEventListener("keydown", next);
        };
        window.addEventListener("keydown", next, { once: true });
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, router, setOpen]);

  function choose(result: Result) { setOpen(false); setQuery(""); router.push(result.href); }
  function onKeyDown(event: React.KeyboardEvent) {
    if (event.key === "ArrowDown") { event.preventDefault(); setActive((index) => Math.min(results.length - 1, index + 1)); }
    if (event.key === "ArrowUp") { event.preventDefault(); setActive((index) => Math.max(0, index - 1)); }
    if (event.key === "Enter" && results[active]) { event.preventDefault(); choose(results[active]); }
  }
  const grouped = results.reduce<Record<string, Result[]>>((acc, result) => { (acc[result.group] ??= []).push(result); return acc; }, {});
  let runningIndex = -1;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="top-[18%] max-w-[620px] translate-y-0 gap-0 overflow-hidden p-0 shadow-2xl">
        <DialogTitle className="sr-only">Command palette</DialogTitle>
        <div className="flex items-center gap-2 border-b px-3">
          <Search className="size-4 text-muted-foreground" aria-hidden />
          <Input ref={inputRef} autoFocus value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={onKeyDown} placeholder="Search models, deployments, artifacts, pages…" className="h-12 border-0 bg-transparent px-0 shadow-none focus-visible:ring-0" aria-label="Search" aria-activedescendant={results[active]?.id} role="combobox" aria-expanded="true" aria-controls="command-results" />
          <kbd className="rounded border px-1.5 py-0.5 text-[9px] text-muted-foreground">ESC</kbd>
        </div>
        <div id="command-results" role="listbox" className="max-h-[420px] overflow-y-auto p-2">
          {results.length === 0 ? <div className="px-4 py-10 text-center text-sm text-muted-foreground">No matching resources.</div> : Object.entries(grouped).map(([group, items]) => (
            <div key={group} className="mb-2">
              <div className="px-2 pb-1 pt-1 text-[9px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">{group}</div>
              {items.map((result) => {
                runningIndex += 1;
                const index = runningIndex;
                const Icon = result.icon;
                return (
                  <button key={result.id} id={result.id} role="option" aria-selected={index === active} onMouseEnter={() => setActive(index)} onClick={() => choose(result)} className={cn("flex w-full items-center gap-3 rounded-md px-2 py-2 text-left", index === active ? "bg-muted" : "hover:bg-muted/60")}>
                    <span className="grid size-7 shrink-0 place-items-center rounded border bg-background"><Icon className="size-3.5" /></span>
                    <span className="min-w-0 flex-1"><span className="block truncate text-sm">{result.label}</span><span className="block truncate text-2xs text-muted-foreground">{result.hint}</span></span>
                    {result.status ? <StatusBadge status={result.status} /> : null}
                    <ArrowRight className={cn("size-3.5 text-muted-foreground", index === active ? "opacity-100" : "opacity-0")} />
                  </button>
                );
              })}
            </div>
          ))}
        </div>
        <div className="flex items-center gap-3 border-t px-3 py-2 text-[10px] text-muted-foreground"><span><kbd className="mono rounded border px-1">↑↓</kbd> navigate</span><span><kbd className="mono rounded border px-1">↵</kbd> open</span><span className="ml-auto flex items-center gap-1"><Sparkles className="size-3" />Sluice command</span></div>
      </DialogContent>
    </Dialog>
  );
}
