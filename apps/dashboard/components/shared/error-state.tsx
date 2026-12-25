"use client";
import { AlertTriangle, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { errorMessageOf } from "@/lib/api/client";
export function ErrorState({ error, onRetry, title = "Could not load this view" }: { error: unknown; onRetry?: () => void; title?: string }) {
  return (
    <div role="alert" className="flex flex-col items-center justify-center rounded-lg border border-destructive/25 bg-destructive/5 px-6 py-12 text-center">
      <AlertTriangle className="mb-3 size-5 text-destructive" aria-hidden />
      <h3 className="text-sm font-medium">{title}</h3>
      <p className="mt-1 max-w-lg text-xs leading-5 text-muted-foreground">{errorMessageOf(error)}</p>
      {onRetry ? <Button size="sm" variant="outline" className="mt-4" onClick={onRetry}><RotateCcw />Retry</Button> : null}
    </div>
  );
}
