import type { LucideIcon } from "lucide-react";
import { Info } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export function MetricCard({ label, value, detail, icon: Icon, unavailable, loading, className }: { label: string; value: string; detail?: string; icon?: LucideIcon; unavailable?: boolean; loading?: boolean; className?: string }) {
  return (
    <Card className={cn("relative overflow-hidden p-4", className)}>
      <div className="flex items-start justify-between gap-3">
        <div className="text-2xs font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}</div>
        {Icon ? <Icon className="size-4 text-muted-foreground/70" aria-hidden /> : null}
      </div>
      {loading ? <Skeleton className="mt-3 h-7 w-24" /> : (
        <div className={cn("mt-2 text-2xl font-semibold tracking-tight tabular-nums", unavailable && "text-base text-muted-foreground")}>{value}</div>
      )}
      <div className="mt-1 min-h-4 text-2xs text-muted-foreground">{detail}</div>
    </Card>
  );
}

export function UnavailableMetric({ label, reason }: { label: string; reason: string }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-1.5 text-2xs font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}<Info className="size-3" aria-hidden /></div>
      <div className="mt-3 text-sm text-muted-foreground">Unavailable</div>
      <div className="mt-1 text-2xs text-muted-foreground/80">{reason}</div>
    </Card>
  );
}
