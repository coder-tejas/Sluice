import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "@/lib/api/client";
afterEach(() => vi.unstubAllGlobals());
describe("apiFetch", () => {
  it("returns parsed JSON for successful requests", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify([{ id: 1 }]), { status: 200, headers: { "content-type": "application/json" } })));
    await expect(apiFetch("/v1/models")).resolves.toEqual([{ id: 1 }]);
    expect(fetch).toHaveBeenCalledWith("/api/control/v1/models", expect.objectContaining({ cache: "no-store" }));
  });
  it("normalizes the control-plane error envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: "HTTP_ERROR", message: "not found", request_id: "req-1" } }), { status: 404, headers: { "content-type": "application/json" } })));
    await expect(apiFetch("/v1/models/missing")).rejects.toMatchObject({ name: "ApiError", status: 404, code: "HTTP_ERROR", message: "not found", requestId: "req-1" } satisfies Partial<ApiError>);
  });
  it("handles 204 responses without parsing a body", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    await expect(apiFetch<void>("/v1/models/x", { method: "DELETE" })).resolves.toBeUndefined();
  });
});
