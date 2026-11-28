import { expect, test } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const screenshots = path.resolve(process.cwd(), "../docs/screenshots");

test("AI section reports missing LLM, persists conversation across reload, and fits mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await page.getByRole("link", { name: /AI assistant/ }).click();
  const assistant = page.locator("#assistant");
  await expect(assistant.getByText("AI provider is not configured")).toBeVisible({ timeout: 15_000 });
  await expect(assistant.getByRole("textbox", { name: "Ask ATMOS AI" })).toBeVisible();
  await assistant.getByRole("button", { name: "New conversation" }).click();
  await expect(assistant.getByText("Weather conversation", { exact: true })).toBeVisible();
  await assistant.getByRole("textbox", { name: "Ask ATMOS AI" }).fill("What was the average temperature in Bogota yesterday?");
  const failedRunResponse = page.waitForResponse((response) => {
    const request = response.request();
    return request.method() === "POST" && new URL(response.url()).pathname.endsWith("/messages/");
  });
  await assistant.getByRole("button", { name: "Send" }).click();
  const response = await failedRunResponse;
  expect(response.status()).toBe(503);
  expect((await response.json() as { run: { status: string } }).run.status).toBe("failed");
  await expect(assistant.getByText("ATMOS AI is not configured.").first()).toBeVisible({ timeout: 10_000 });
  await page.reload();
  await page.getByRole("link", { name: /AI assistant/ }).click();
  const reloadedAssistant = page.locator("#assistant");
  await reloadedAssistant.scrollIntoViewIfNeeded();
  await expect(reloadedAssistant.getByText("AI provider is not configured")).toBeVisible({ timeout: 15_000 });
  await expect(reloadedAssistant.getByText("Weather conversation", { exact: true })).toBeVisible();
  await expect(reloadedAssistant.getByText("What was the average temperature in Bogota yesterday?")).toBeVisible();
  await expect(reloadedAssistant.getByText("ATMOS AI is not configured.").first()).toBeVisible();

  await mkdir(screenshots, { recursive: true });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: path.join(screenshots, "phase5-ai-desktop.png"), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: path.join(screenshots, "phase5-ai-mobile.png"), fullPage: true });
});
