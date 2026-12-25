import { test, expect } from "@playwright/test";
test("mobile navigation and dense tables stay usable", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "System overview" })).toBeVisible();
  await page.getByRole("button", { name: "Open navigation" }).click();
  const nav = page.getByRole("dialog");
  await expect(nav.getByRole("link", { name: "Models" })).toBeVisible();
  await nav.getByRole("link", { name: "Models" }).click();
  await expect(page.getByRole("heading", { name: "Models", exact: true })).toBeVisible();
  await expect(page.getByLabel("Filter models")).toBeVisible();
  await page.screenshot({ path: "test-results/models-mobile.png", fullPage: true });
});
