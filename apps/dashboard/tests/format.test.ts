import { describe, expect, it } from "vitest";
import { bucketUsage, aggregateOutcomes } from "@/lib/format";
import { formatBytes, formatDuration, formatPercent, titleCase } from "@/lib/utils";
import type { UsageRecord } from "@/lib/types";
const base: UsageRecord = { id: 1, request_id: "request-12345678", api_key_id: null, requested_model: "qwen", model_version_id: 1, deployment_id: 1, prompt_tokens: 2, completion_tokens: 3, total_tokens: 5, usage_status: "complete", streaming: false, outcome: "success", status_code: 200, started_at: new Date().toISOString(), completed_at: new Date().toISOString(), duration_ms: 120, created_at: new Date().toISOString() };
describe("format helpers", () => {
  it("formats storage and durations without fabricating", () => {
    expect(formatBytes(1024)).toBe("1.0 KiB");
    expect(formatBytes(null)).toBe("—");
    expect(formatDuration(450)).toBe("450 ms");
    expect(formatDuration(1510)).toBe("1.51 s");
    expect(formatPercent(0.256)).toBe("25.6%");
    expect(titleCase("text_generation")).toBe("Text Generation");
  });
  it("aggregates and buckets real usage records", () => {
    const records: UsageRecord[] = [base, { ...base, id: 2, outcome: "timeout", duration_ms: 3000 }];
    expect(aggregateOutcomes(records)).toEqual({ success: 1, timeout: 1 });
    const buckets = bucketUsage(records, 24);
    expect(buckets).toHaveLength(12);
    expect(buckets.reduce((sum, bucket) => sum + bucket.requests, 0)).toBe(2);
    expect(buckets.reduce((sum, bucket) => sum + bucket.tokens, 0)).toBe(10);
  });
});
