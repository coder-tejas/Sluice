import { test, expect } from "@playwright/test";

test("deployment actions move through ready, stopped, and deleted states", async ({ page }) => {
  let observed = "stopped";
  let deleted = false;
  const deployment = () => ({
    id: 1,
    name: "deployment-lifecycle-test",
    model_version_id: 42,
    runtime: "llama_cpp_external",
    desired_state: observed === "ready" ? "ready" : "stopped",
    observed_state: observed,
    worker_endpoint: "http://worker:8080",
    runtime_config: {},
    failure_reason: null,
    last_health_check_at: new Date().toISOString(),
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  });
  await page.route("**/api/control/v1/deployments**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "POST" && url.pathname.endsWith("/start")) {
      observed = "ready";
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(deployment()) });
    }
    if (request.method() === "POST" && url.pathname.endsWith("/stop")) {
      observed = "stopped";
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(deployment()) });
    }
    if (request.method() === "DELETE") {
      deleted = true;
      return route.fulfill({ status: 204 });
    }
    if (url.pathname.endsWith("/status")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: 1, desired_state: "ready", observed_state: observed, worker_endpoint: "http://worker:8080", worker_healthy: observed === "ready", health_error: null, last_health_check_at: new Date().toISOString(), failure_reason: null }) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(deleted ? [] : [deployment()]) });
  });
  await page.goto("/deployments");
  const row = page.getByRole("row").filter({ hasText: "deployment-lifecycle-test" });
  await expect(row.getByText("Stopped")).toBeVisible();
  await row.getByRole("button", { name: "Start deployment-lifecycle-test" }).click();
  await expect(row.getByText("Ready")).toBeVisible();
  const toastClose = page.locator("[data-sonner-toast] [data-close-button]").first();
  if (await toastClose.isVisible().catch(() => false)) await toastClose.click();
  await row.getByRole("button", { name: "Stop deployment-lifecycle-test" }).click();
  await expect(row.getByText("Stopped")).toBeVisible();
  if (await toastClose.isVisible().catch(() => false)) await toastClose.click();
  await row.getByRole("button", { name: "Delete deployment-lifecycle-test" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete deployment" }).click();
  await expect(row).toBeHidden();
});
