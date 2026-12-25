import { describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { hashFile, inferFormat } from "@/lib/upload";
describe("artifact hashing", () => {
  it("streams a browser File and returns the canonical SHA-256", async () => {
    const bytes = new TextEncoder().encode("verified-sluice-artifact");
    const file = new File([bytes], "model.gguf", { type: "application/octet-stream" });
    const expected = createHash("sha256").update(Buffer.from(bytes)).digest("hex");
    const progress: number[] = [];
    await expect(hashFile(file, (fraction) => progress.push(fraction), new AbortController().signal)).resolves.toBe(expected);
    expect(progress.at(-1)).toBe(1);
  });
  it("aborts before hashing when cancellation is requested", async () => {
    const controller = new AbortController();
    controller.abort();
    const file = new File([new Uint8Array(32)], "model.gguf");
    await expect(hashFile(file, vi.fn(), controller.signal)).rejects.toMatchObject({ name: "AbortError" });
  });
  it("infers artifact formats without inventing metadata", () => {
    expect(inferFormat([new File(["x"], "model.safetensors")])).toBe("safetensors");
    expect(inferFormat([new File(["x"], "a.json"), new File(["y"], "b.bin")])).toBe("bundle");
  });
});
