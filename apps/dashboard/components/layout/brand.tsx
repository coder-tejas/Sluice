import Link from "next/link";
import { cn } from "@/lib/utils";
export function Brand({ collapsed = false, className }: { collapsed?: boolean; className?: string }) {
  return (
    <Link href="/" className={cn("group flex items-center gap-2.5", className)} aria-label="Sluice overview">
      <span className="relative grid size-7 shrink-0 place-items-center rounded-md border border-primary/30 bg-primary/10 text-primary shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]">
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden>
          <path d="M5 7h9a3.5 3.5 0 0 1 0 7H9a3.5 3.5 0 0 0 0 7h9" />
          <circle cx="5" cy="18" r="1" fill="currentColor" stroke="none" />
        </svg>
      </span>
      {!collapsed ? <span className="flex flex-col leading-none"><span className="text-sm font-semibold tracking-tight">Sluice</span><span className="mt-1 text-[9px] uppercase tracking-[0.16em] text-muted-foreground">Model infrastructure</span></span> : null}
    </Link>
  );
}
