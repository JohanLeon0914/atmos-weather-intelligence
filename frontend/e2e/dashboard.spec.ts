import { expect, test } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const screenshots = path.resolve(process.cwd(), "../docs/screenshots");

test("backend unavailable keeps the dashboard truthful at desktop and mobile sizes", async ({ page }) => {
  await page.route(/\/(health|api)\//, (route) => route.abort());
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page.getByText("Backend unavailable")).toBeVisible();
  await expect(page.getByText("Updates paused")).toBeVisible();
  await expect(page.getByText("Could not load city catalog")).toBeVisible();
  await expect(page.getByText("Weather data is unavailable").first()).toBeVisible();
  await expect(page.getByText("Synthetic demo")).toHaveCount(0);
  await expect(page.getByText("18.2")).toHaveCount(0);
  await mkdir(screenshots, { recursive: true });
  await page.screenshot({ path: path.join(screenshots, "phase4-backend-unavailable-desktop.png"), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByText("Updates paused")).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: path.join(screenshots, "phase4-backend-unavailable-mobile.png"), fullPage: true });
});

test("Redis degradation is visible while persisted history remains usable", async ({ page }) => {
  const readiness = await page.request.get("/health/ready/");
  test.skip(readiness.status() !== 200 || (await readiness.json()).status !== "degraded", "requires the Compose Redis service to be stopped");
  await page.goto("/");
  await expect(page.getByText("Service is running in degraded mode")).toBeVisible();
  await expect(page.locator(".observations-table tbody tr").first()).toBeVisible({ timeout: 15_000 });
});

test("PostgreSQL outage is visible without claiming synthetic or fresh data", async ({ page }) => {
  const readiness = await page.request.get("/health/ready/");
  test.skip(readiness.status() !== 503, "requires the Compose PostgreSQL service to be stopped");
  await page.goto("/");
  await expect(page.getByText("Backend unavailable")).toBeVisible();
  await expect(page.getByText("Synthetic demo")).toHaveCount(0);
  await expect(page.getByText("20.4")).toHaveCount(0);
});

test("persisted dashboard, history, export, WebSocket recovery, and responsive layout", async ({ page, context }) => {
  // Keep this browser journey read-only against the real-provider runtime.
  // Lease/refresh side effects are covered separately; never issue provider requests here.
  await page.route("**/api/v1/weather/monitor/", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ lease_seconds: 1800 }) }),
  );
  await page.route("**/api/v1/weather/refresh/", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ results: [] }) }),
  );
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Weather, in context." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Current conditions" })).toBeVisible();
  await expect(page.getByText("Bogotá, CO").first()).toBeVisible();
  await expect(page.getByText("Bucaramanga, CO").first()).toBeVisible();
  await expect(page.getByText(/Synthetic demo|Real provider data/).first()).toBeVisible();
  await expect(page.getByText("Real-time connected")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Temperature trend")).toBeVisible();
  await expect(page.locator(".weather-chart canvas").first()).toBeVisible();
  await expect(page.locator(".observations-table tbody tr").first()).toBeVisible();

  await page.locator('.pagination-row .ant-select[aria-label="Rows per page"]').click();
  const pageSizeRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname.endsWith("/api/v1/weather/") && url.searchParams.get("page_size") === "50";
  });
  await page.locator(".ant-select-dropdown .ant-select-item-option-content").getByText("50 / page", { exact: true }).click();
  await pageSizeRequest;
  await expect(page.locator(".pagination-row")).toContainText("50 / page");
  const catalog = await page.request.get("/api/v1/cities/?page_size=100");
  const cityPayload = await catalog.json() as { results: { id: string; name: string }[] };
  const londonId = cityPayload.results.find((city) => city.name === "London")?.id;
  expect(londonId).toBeTruthy();
  const londonHistoryRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname.endsWith("/api/v1/weather/") && url.searchParams.get("city_id") === londonId;
  });
  await page.getByLabel("History city filter").first().click();
  await page.locator(".ant-select-dropdown").getByText("London, GB", { exact: true }).click();
  await londonHistoryRequest;
  await expect(page.locator(".observations-table tbody tr").first().locator("td").nth(1)).toHaveText("London, GB");

  await mkdir(screenshots, { recursive: true });
  await page.screenshot({ path: path.join(screenshots, "phase4-dashboard-desktop.png"), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: /Export CSV/ }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.csv$/i);

  await page.getByRole("button", { name: /Refresh cities/ }).click();
  await expect(page.getByText(/Refresh request completed|too many requests|temporarily unavailable/i)).toBeVisible({ timeout: 15_000 });

  await context.setOffline(true);
  await expect(page.getByText(/Updates paused|Reconnecting|Real-time unavailable/)).toBeVisible({ timeout: 15_000 });
  await context.setOffline(false);
  await expect(page.getByText("Real-time connected")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Synthetic demo|Real provider data/).first()).toBeVisible();
  await expect(page.locator(".ant-message-notice")).toHaveCount(0, { timeout: 8_000 });

  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await expect(page.getByRole("heading", { name: "Weather, in context." })).toBeVisible();
  await expect(page.getByRole("button", { name: /Export CSV/ })).toBeVisible();
  await page.screenshot({ path: path.join(screenshots, "phase4-dashboard-mobile.png"), fullPage: true });
});
