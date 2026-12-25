"use client";
import type { ReactNode } from "react";
type Entry = { dataKey?: string | number | ((obj: unknown) => unknown); name?: string | number; value?: string | number | readonly (string | number)[]; color?: string };
type Props = { active?: boolean; payload?: ReadonlyArray<Entry>; label?: ReactNode; formatValue?: (value: number, name: string) => string };
export function ChartTooltip({ active, payload, label, formatValue }: Props) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border bg-popover px-2.5 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium">{label}</div>
      {payload.map((item) => (
        <div key={String(item.dataKey)} className="flex items-center justify-between gap-4 py-0.5 text-muted-foreground">
          <span className="flex items-center gap-1.5"><span className="size-1.5 rounded-sm" style={{ background: item.color }} />{item.name}</span>
          <span className="mono tabular-nums text-foreground">{formatValue ? formatValue(Number(item.value), String(item.name)) : String(item.value)}</span>
        </div>
      ))}
    </div>
  );
}
