"use client";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ranges, type RangeKey } from "@/lib/api/hooks";
export function TimeRange({ value, onChange }: { value: RangeKey; onChange: (value: RangeKey) => void }) {
  return (
    <Select value={value} onValueChange={(next) => onChange(next as RangeKey)}>
      <SelectTrigger className="h-8 w-[126px] text-xs" aria-label="Time range"><SelectValue /></SelectTrigger>
      <SelectContent>{(Object.entries(ranges) as [RangeKey, { label: string }][]).map(([key, range]) => <SelectItem key={key} value={key}>{range.label}</SelectItem>)}</SelectContent>
    </Select>
  );
}
