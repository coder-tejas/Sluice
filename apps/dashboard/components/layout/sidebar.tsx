"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { PanelLeftClose, PanelLeftOpen, Command } from "lucide-react";
import { Brand } from "@/components/layout/brand";
import { navigation } from "@/lib/navigation";
import { useUiStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Button } from "@/components/ui/button";

export function SidebarContent({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <div className="flex h-full flex-col">
      <div className={cn("flex h-14 shrink-0 items-center border-b px-3", collapsed ? "justify-center" : "justify-between")}>
        <Brand collapsed={collapsed} />
        {!collapsed ? <span className="rounded border px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wider text-muted-foreground">OSS</span> : null}
      </div>
      <nav aria-label="Primary" className="flex-1 overflow-y-auto px-2 py-4">
        {navigation.map((section) => (
          <div key={section.label} className="mb-5">
            {!collapsed ? <div className="mb-1.5 px-2 text-[9px] font-semibold uppercase tracking-[0.14em] text-muted-foreground/70">{section.label}</div> : <div className="mx-auto mb-2 h-px w-6 bg-border" />}
            <ul className="space-y-0.5">
              {section.items.map((item) => {
                const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
                const Icon = item.icon;
                const link = (
                  <Link href={item.href} onClick={onNavigate} aria-current={active ? "page" : undefined} className={cn("group relative flex items-center rounded-md py-1.5 text-[13px] transition-colors", collapsed ? "justify-center px-2" : "gap-2.5 px-2", active ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
                    {active ? <span className="absolute inset-y-1 left-0 w-0.5 rounded-full bg-primary" /> : null}
                    <Icon className="size-4 shrink-0" aria-hidden />
                    {!collapsed ? <span className="min-w-0 flex-1 truncate">{item.label}</span> : null}
                    {!collapsed && item.planned ? <span className="rounded border border-border/70 px-1 py-px text-[8px] font-medium uppercase tracking-wide text-muted-foreground/70">Soon</span> : null}
                  </Link>
                );
                return <li key={item.href}>{collapsed ? <Tooltip><TooltipTrigger asChild>{link}</TooltipTrigger><TooltipContent side="right">{item.label}{item.planned ? " · Planned" : ""}</TooltipContent></Tooltip> : link}</li>;
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="border-t p-2">
        <button onClick={() => useUiStore.getState().setCommandOpen(true)} className={cn("flex w-full items-center rounded-md text-xs text-muted-foreground hover:bg-muted hover:text-foreground", collapsed ? "justify-center p-2" : "justify-between px-2 py-1.5")} aria-label="Open command palette">
          <span className="flex items-center gap-2"><Command className="size-3.5" />{!collapsed ? "Command" : null}</span>
          {!collapsed ? <kbd className="rounded border bg-background px-1.5 py-0.5 text-[9px]">⌘K</kbd> : null}
        </button>
      </div>
    </div>
  );
}

export function DesktopSidebar() {
  const collapsed = useUiStore((state) => state.sidebarCollapsed);
  const toggle = useUiStore((state) => state.toggleSidebar);
  return (
    <aside className={cn("fixed inset-y-0 left-0 z-30 hidden border-r bg-card/40 transition-[width] duration-200 lg:block", collapsed ? "w-[64px]" : "w-[232px]")}>
      <SidebarContent collapsed={collapsed} />
      <Button variant="ghost" size="icon-sm" onClick={toggle} className="absolute -right-3 top-[68px] z-40 rounded-full border bg-background shadow-sm" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
        {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
      </Button>
    </aside>
  );
}
