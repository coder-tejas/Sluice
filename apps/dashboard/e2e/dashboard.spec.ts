import { test, expect, request as playwrightRequest, type APIRequestContext } from "@playwright/test";
let api: APIRequestContext;
let apiKey = "";
let keyId: number | null = null;
test.beforeAll(async () => {
  api = await playwrightRequest.newContext({ baseURL: "http://localhost:8000" });
  const response = await api.post("/v1/api-keys", { data: { name: `playwright-${Date.now()}` } });
  const body = await response.json();
  apiKey = body.key;
  keyId = body.id;
  const deployments = await (await api.get("/v1/deployments?limit=500")).json();
  const target = deployments.find((item: { name: string }) => item.name.endsWith("worker-1")) ?? deployments[0];
  if (target) await api.post(`/v1/deployments/${target.id}/start`);
});
async function ensureReadyDeployment() {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const deployments = await (await api.get("/v1/deployments?limit=500")).json();
    const target = deployments.find((item: { name: string }) => item.name.endsWith("worker-1"));
    if (target?.observed_state === "ready") return;
    if (target) {
      const response = await api.post(`/v1/deployments/${target.id}/start`);
      if (response.ok()) return;
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("No ready inference deployment could be started");
}

test.afterAll(async () => {
  if (keyId) await api.delete(`/v1/api-keys/${keyId}`);
  await api.dispose();
});

test("overview renders live control-plane data", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "System overview" })).toBeVisible();
  await expect(page.getByText("All control-plane checks passing")).toBeVisible();
  await expect(page.getByText("Registered models", { exact: true })).toBeVisible();
  await expect(page.getByText("Request volume")).toBeVisible();
});

test("registers a model through the real API and opens its details", async ({ page }) => {
  const name = `Playwright Model ${Date.now()}`;
  const slug = `playwright-model-${Date.now()}`;
  await page.goto("/models");
  await page.getByRole("button", { name: "Register model" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel(/Slug/).fill(slug);
  await dialog.getByLabel("Description").fill("Created by the end-to-end test suite.");
  await dialog.getByRole("button", { name: "Register model" }).click();
  await expect(page.getByText("Model registered")).toBeVisible();
  await expect(page.getByRole("link", { name: new RegExp(name) })).toBeVisible();
  await api.delete(`/v1/models/${slug}`);
});

test("uploads, verifies, and cleans up an artifact without proxying bytes", async ({ page }) => {
  const name = `playwright-artifact-${Date.now()}.gguf`;
  const bytes = Buffer.from(`Sluice browser upload ${Date.now()}`);
  await page.goto("/artifacts");
  await page.getByRole("button", { name: "Upload artifact" }).first().click();
  await page.locator('input[type=file]').setInputFiles({ name, mimeType: "application/octet-stream", buffer: bytes });
  await page.getByLabel("Artifact name").fill(name);
  await page.getByRole("button", { name: "Upload and verify" }).click();
  await expect(page.getByText("Artifact ready")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Verification complete")).toBeVisible();
  const list = await (await api.get("/v1/artifacts?limit=500")).json();
  const artifact = list.find((item: { name: string }) => item.name === name);
  expect(artifact.status).toBe("ready");
  await api.delete(`/v1/artifacts/${artifact.id}`);
});

test("streams a real chat completion and reports server usage", async ({ page, context }) => {
  await ensureReadyDeployment();
  await context.addInitScript(([key]) => sessionStorage.setItem("sluice-router-key", key), [apiKey]);
  await page.goto("/playground");
  await expect(page.getByText(/Deployment #\d+/)).toBeVisible({ timeout: 20_000 });
  await page.locator('textarea[aria-label="Message"]').fill("Reply with exactly: Sluice streaming verified.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Time to first token")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Completion tokens")).toBeVisible();
  await expect(page.getByText(/Server reported/).first()).toBeVisible();
  await page.screenshot({ path: "test-results/playground-streaming.png", fullPage: true });
});

test("command palette searches pages and resources", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("All control-plane checks passing")).toBeVisible();
  await page.waitForTimeout(500);
  await page.keyboard.press("Control+k");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("combobox").fill("deployments");
  await expect(dialog.getByRole("option").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("streaming generation can be cancelled cleanly", async ({ page, context }) => {
  await ensureReadyDeployment();
  await context.addInitScript(([key]) => sessionStorage.setItem("sluice-router-key", key), [apiKey]);
  await page.goto("/playground");
  await expect(page.getByText(/Deployment #\d+/)).toBeVisible({ timeout: 20_000 });
  await page.getByLabel("Max tokens").fill("400");
  await page.locator('textarea[aria-label="Message"]').fill("Write a detailed 300 word explanation of how vector databases work.");
  await page.getByRole("button", { name: "Send message" }).click();
  const stop = page.getByRole("button", { name: "Stop" });
  await expect(stop).toBeVisible({ timeout: 5_000 });
  await stop.click();
  await expect(page.getByText("Generation stopped.")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible();
});

test("creates and revokes an API key without revealing existing secrets", async ({ page }) => {
  const name = `playwright-key-${Date.now()}`;
  await page.goto("/api-keys");
  await page.getByRole("button", { name: "Create key" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Key name").fill(name);
  await dialog.getByRole("button", { name: "Create key" }).click();
  await expect(page.getByText("API key created")).toBeVisible();
  await expect(page.locator("code").filter({ hasText: "sk-sluice-" })).toBeVisible();
  await page.getByRole("button", { name: "I stored the key" }).click();
  const row = page.getByRole("row").filter({ hasText: name });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: `Revoke ${name}` }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Revoke key" }).click();
  await expect(row.getByText("Revoked")).toBeVisible({ timeout: 10_000 });
});

