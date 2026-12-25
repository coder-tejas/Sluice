import { describe, expect, it, vi } from "vitest";
import { createSseParser } from "@/lib/sse";
describe("createSseParser", () => {
  it("parses events split across arbitrary network chunks", () => {
    const events: Array<{ event: string; data: string }> = [];
    const parser = createSseParser((event) => events.push(event));
    parser.push('data: {"choices":[{"delta":{"cont');
    parser.push('ent":"Hel"}}]}\n\ndata: {"choices":[{"delta":{"content":"lo"}}]}\n\n');
    expect(events).toHaveLength(2);
    expect(JSON.parse(events[0].data).choices[0].delta.content).toBe("Hel");
    expect(JSON.parse(events[1].data).choices[0].delta.content).toBe("lo");
  });
  it("supports CRLF, comments, multiline data and final flush", () => {
    const handler = vi.fn();
    const parser = createSseParser(handler);
    parser.push(": keepalive\r\nevent: custom\r\ndata: line one\r\ndata: line two\r\n\r\n");
    parser.push("data: [DONE]");
    parser.flush();
    expect(handler).toHaveBeenNthCalledWith(1, { event: "custom", data: "line one\nline two" });
    expect(handler).toHaveBeenNthCalledWith(2, { event: "message", data: "[DONE]" });
  });
  it("ignores blank keepalive blocks", () => {
    const handler = vi.fn();
    const parser = createSseParser(handler);
    parser.push("\n\n\n\n");
    expect(handler).not.toHaveBeenCalled();
  });
});
