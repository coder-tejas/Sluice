"use client";
import { useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, Search, Settings } from "lucide-react";
import { Breadcrumbs } from "@/components/layout/breadcrumbs";
import { ConnectionIndicator } from "@/components/layout/connection-indicator";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { Button } from "@/components/ui/button";
import { useUiStore } from "@/lib/store";
import { pageTitles } from "@/lib/navigation";
export function Header() {
  const setMobileOpen = useUiStore((state) => state.setMobileNavOpen);
  const setCommandOpen = useUiStore((state) => state.setCommandOpen);
  const pathname = usePathname();
  useEffect(() => {
    const root = pathname === "/" ? "/" : `/${pathname.split("/").filter(Boolean)[0]}`;
    document.title = `${pageTitles[root] ?? "Console"} · Sluice`;
  }, [pathname]);
  return (
    <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b bg-background/85 px-4 backdrop-blur-md lg:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <Button variant="ghost" size="icon-sm" className="lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu /></Button>
        <Breadcrumbs />
      </div>
      <div className="flex items-center gap-2">
        <button onClick={() => setCommandOpen(true)} className="hidden h-8 w-[210px] items-center justify-between rounded-md border bg-muted/30 px-2.5 text-xs text-muted-foreground transition-colors hover:bg-muted/60 sm:flex" aria-label="Search resources and pages">
          <span className="flex items-center gap-2"><Search className="size-3.5" />Search or jump to…</span>
          <kbd className="rounded border bg-background px-1 py-0.5 text-[9px]">⌘K</kbd>
        </button>
        <ConnectionIndicator />
        <ThemeToggle />
        <Button asChild variant="ghost" size="icon-sm" aria-label="Settings"><Link href="/settings"><Settings /></Link></Button>
      </div>
    </header>
  );
}
