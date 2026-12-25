"use client";
import { useHealth } from "@/lib/api/hooks";
import { publicConfig } from "@/lib/env";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
export function ConnectionIndicator() {
  const health = useHealth();
  const online = health.isSuccess;
  const checking = health.isLoading;
  return (
    <div className="hidden items-center gap-3 sm:flex">
      <Tooltip>
        <TooltipTrigger asChild>
          <div className="flex items-center gap-1.5 text-2xs text-muted-foreground" aria-live="polite">
            <span className={`size-1.5 rounded-full ${checking ? "animate-pulse-dot bg-warning" : online ? "bg-success" : "bg-destructive"}`} />
            <span>{checking ? "Connecting" : online ? "API online" : "API offline"}</span>
          </div>
        </TooltipTrigger>
        <TooltipContent>{online ? "Control plane readiness check passed" : checking ? "Checking control-plane readiness" : "Control plane is unreachable. Some data may be stale."}</TooltipContent>
      </Tooltip>
      <span className="rounded border bg-muted/40 px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wider text-muted-foreground">{publicConfig.environment}</span>
    </div>
  );
}
