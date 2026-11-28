import { expect, test } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const screenshots = path.resolve(process.cwd(), "../docs/screenshots");

test("chat UI renders a controlled tool trace without calling a live LLM", async ({ page }) => {
  const conversation = {
    id: "phase6-eval-conversation",
    title: "Weather conversation",
    created_at: "2026-11-26T10:00:00Z",
    updated_at: "2026-11-26T10:00:00Z",
  };
  const messages: Array<Record<string, unknown>> = [];
  await page.route("**/api/v1/conversations/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/api/v1/conversations/" && request.method() === "GET") {
      return route.fulfill({
        json: {
          count: 1,
          next: null,
          previous: null,
          results: [conversation],
          csrf_token: "controlled-test-csrf",
          agent: { status: "available", model: "deterministic/fake" },
        },
      });
    }
    if (url.pathname === "/api/v1/conversations/" && request.method() === "POST") {
      return route.fulfill({ json: conversation, status: 201 });
    }
    if (url.pathname.endsWith("/messages/") && request.method() === "GET") {
      return route.fulfill({ json: { count: messages.length, next: null, previous: null, results: messages } });
    }
    if (url.pathname.endsWith("/messages/") && request.method() === "POST") {
      const body = request.postDataJSON() as { content: string };
      const now = "2026-11-26T10:01:00Z";
      const userMessage = { id: "eval-user-message", role: "user", content: body.content, created_at: now };
      const assistantMessage = {
        id: "eval-assistant-message",
        role: "assistant",
        content: "Synthetic evaluation data: average temperature is 15.00 °C from two observations.",
        created_at: now,
        run: {
          id: "eval-run",
          status: "completed",
          model: "deterministic/fake",
          iterations: 2,
          duration_ms: 8,
          error_code: null,
          token_usage: null,
          tools: [{
            id: "eval-tool-call",
            name: "calcular_estadistica",
            status: "succeeded",
            arguments: { metric: "temperature_c", operation: "average" },
            result: { status: "ok", data: { value: "15.00", unit: "°C", observation_count: 2, evidence: { provider: "evaluation", synthetic: true } } },
            duration_ms: 2,
            error_code: null,
          }],
        },
      };
      const run = {
        id: "eval-run",
        status: "completed",
        model: "deterministic/fake",
        iterations: 2,
        duration_ms: 8,
        error_code: null,
        token_usage: null,
        tools: assistantMessage.run.tools,
      };
      messages.push(userMessage, assistantMessage);
      return route.fulfill({
        status: 201,
        json: { user_message: userMessage, assistant_message: assistantMessage, run, replayed: false },
      });
    }
    return route.fulfill({ status: 404, json: { error: { message: "Not found" } } });
  });

  await page.goto("/");
  const assistant = page.locator("#assistant");
  await assistant.scrollIntoViewIfNeeded();
  const input = assistant.getByRole("textbox", { name: "Ask ATMOS AI" });
  await input.fill("What was the persisted average temperature?");
  await assistant.getByRole("button", { name: "Send" }).click();
  await expect(assistant.getByText(/average temperature is 15.00/)).toBeVisible();
  await assistant.getByText("calcular_estadistica").click();
  await expect(assistant.getByText(/15.00 °C; 2 observations/)).toBeVisible();
  await expect(assistant.getByText(/provider.*evaluation.*synthetic.*true/s)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await mkdir(screenshots, { recursive: true });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: path.join(screenshots, "phase6-agent-mocked-desktop.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: path.join(screenshots, "phase6-agent-mocked-mobile.png"), fullPage: true });
});
