import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
export function EmptyState({ icon: Icon, title, description, action, className }: { icon: LucideIcon; title: string; description: string; action?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center rounded-lg border border-dashed bg-muted/20 px-6 py-14 text-center", className)}>
      <div className="mb-3 rounded-md border bg-background p-2.5 text-muted-foreground shadow-sm"><Icon className="size-5" aria-hidden /></div>
      <h3 className="text-sm font-medium">{title}</h3>
      <p className="mt-1 max-w-md text-xs leading-5 text-muted-foreground">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}
