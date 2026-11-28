import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AgentAssistant } from "./AgentAssistant";

const api = vi.hoisted(() => ({
  createConversation: vi.fn(),
  fetchConversations: vi.fn(),
  fetchMessages: vi.fn(),
  sendMessage: vi.fn(),
}));
vi.mock("./api", () => api);

const conversation = { id: "conversation-1", title: "Saved weather", created_at: "2026-11-26T00:00:00Z", updated_at: "2026-11-26T00:00:00Z" };

function renderAssistant() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><AgentAssistant /></QueryClientProvider>);
}

describe("ATMOS AI", () => {
  beforeEach(() => {
    api.fetchConversations.mockResolvedValue({ count: 1, next: null, previous: null, results: [conversation], csrf_token: "csrf", agent: { status: "unavailable", model: "gemini/gemini-2.5-flash" } });
    api.fetchMessages.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
    api.createConversation.mockResolvedValue(conversation);
    api.sendMessage.mockReset();
  });

  it("clearly reports missing LLM configuration and offers a truthful empty conversation", async () => {
    renderAssistant();
    expect(await screen.findByText("AI provider is not configured")).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Ask ATMOS AI" })).toBeTruthy();
    expect(screen.queryByText("gemini/gemini-2.5-flash")).toBeNull();
    expect(api.sendMessage).not.toHaveBeenCalled();
  });

  it("renders persisted, sanitized tool evidence", async () => {
    api.fetchMessages.mockResolvedValue({
      count: 2, next: null, previous: null, results: [
        { id: "u1", role: "user", content: "Average?", created_at: "2026-11-26T00:00:00Z" },
        { id: "a1", role: "assistant", content: "Synthetic demo data (not real-world measurements). Mean: 18 C.", created_at: "2026-11-26T00:00:01Z", run: { id: "run-1", status: "completed", model: "fake/test", iterations: 1, duration_ms: 21, error_code: null, token_usage: null, tools: [{ id: "tool-1", name: "calcular_estadistica", status: "succeeded", arguments: { metric: "temperature_c" }, result: { status: "ok", data: { value: "18.00", unit: "C", observation_count: 4, evidence: { synthetic: true, provider: "demo" } } }, duration_ms: 4, error_code: null }] } },
      ],
    });
    renderAssistant();
    fireEvent.click(await screen.findByText("calcular_estadistica"));
    expect(await screen.findByText(/18.00 C; 4 observations/)).toBeTruthy();
    expect(screen.getByText(/Synthetic demo data/)).toBeTruthy();
  });

  it("renders assistant markup as inert text", async () => {
    const payload = '<img src=x onerror="alert(1)">';
    api.fetchMessages.mockResolvedValue({
      count: 1,
      next: null,
      previous: null,
      results: [
        {
          id: "a-xss",
          role: "assistant",
          content: payload,
          created_at: "2026-11-26T00:00:00Z",
        },
      ],
    });
    renderAssistant();
    expect(await screen.findByText(payload)).toBeTruthy();
    expect(document.querySelector("img[src='x']")).toBeNull();
  });

  it("submits a message once using the selected conversation", async () => {
    api.sendMessage.mockResolvedValue({
      user_message: { id: "u1", role: "user", content: "Average?", created_at: "2026-11-26T00:00:00Z" },
      assistant_message: { id: "a1", role: "assistant", content: "AI provider is not configured.", created_at: "2026-11-26T00:00:01Z" },
      replayed: false,
      run: { id: "run-1", status: "failed", model: "gemini/test", iterations: 0, duration_ms: 1, error_code: "llm_not_configured", token_usage: null, tools: [] },
    });
    renderAssistant();
    const input = await screen.findByRole("textbox", { name: "Ask ATMOS AI" });
    fireEvent.change(input, { target: { value: "Average?" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(api.sendMessage).toHaveBeenCalledTimes(1));
    expect(api.sendMessage).toHaveBeenCalledWith("conversation-1", "Average?", "csrf", expect.any(String));
  });
});
