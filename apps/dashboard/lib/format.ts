import type { UsageRecord } from "@/lib/types";

export type Bucket = { label: string; requests: number; successes: number; failures: number; tokens: number; p50: number; p95: number; p99: number };

function percentile(values: number[], p: number): number {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1);
  return sorted[Math.max(0, index)];
}

export function bucketUsage(records: UsageRecord[], hours: number): Bucket[] {
  const now = Date.now();
  const bucketCount = hours <= 1 ? 12 : hours <= 24 ? 12 : hours <= 168 ? 14 : 15;
  const width = (hours * 3_600_000) / bucketCount;
  const buckets = Array.from({ length: bucketCount }, (_, index) => {
    const date = new Date(now - width * (bucketCount - 1 - index));
    return {
      label: hours <= 24 ? date.toLocaleTimeString("en-US", { hour: "numeric" }) : date.toLocaleDateString("en-US", { month: "short", day: "numeric" }),
      requests: 0, successes: 0, failures: 0, tokens: 0, durations: [] as number[], start: now - width * (bucketCount - index), end: now - width * (bucketCount - 1 - index),
    };
  });
  for (const record of records) {
    const at = new Date(record.started_at).getTime();
    const bucket = buckets.find((item) => at >= item.start && at < item.end) ?? buckets[buckets.length - 1];
    bucket.requests += 1;
    if (record.outcome === "success") bucket.successes += 1; else bucket.failures += 1;
    bucket.tokens += record.total_tokens ?? 0;
    bucket.durations.push(record.duration_ms);
  }
  return buckets.map(({ durations, ...bucket }) => ({
    ...bucket,
    p50: Math.round(percentile(durations, 50)),
    p95: Math.round(percentile(durations, 95)),
    p99: Math.round(percentile(durations, 99)),
  }));
}

export function aggregateOutcomes(records: UsageRecord[]) {
  return records.reduce<Record<string, number>>((result, record) => {
    result[record.outcome] = (result[record.outcome] ?? 0) + 1;
    return result;
  }, {});
}
