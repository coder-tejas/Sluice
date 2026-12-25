"use client";
import type { ReactNode } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
export function ChartCard({ title, description, action, children, loading, empty, emptyLabel = "No data in this time range" }: { title: string; description?: string; action?: ReactNode; children: ReactNode; loading?: boolean; empty?: boolean; emptyLabel?: string }) {
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-3 pb-2">
        <div><CardTitle>{title}</CardTitle>{description ? <CardDescription className="mt-0.5">{description}</CardDescription> : null}</div>
        {action}
      </CardHeader>
      <CardContent className="pt-2">
        {loading ? <Skeleton className="h-[220px] w-full" /> : empty ? <div className="grid h-[220px] place-items-center rounded-md border border-dashed bg-muted/20 text-xs text-muted-foreground">{emptyLabel}</div> : children}
      </CardContent>
    </Card>
  );
}
