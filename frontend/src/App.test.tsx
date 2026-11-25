import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App, connectivityPresentation, fetchReadiness } from "./App";

describe("ATMOS application shell", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("renders branding, dashboard placeholder, and connectivity loading state", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const html = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <App />
      </QueryClientProvider>,
    );

    expect(html).toContain("ATMOS");
    expect(html).toContain("Weather dashboard");
    expect(html).toContain("No weather data yet");
    expect(html).toContain("Checking backend connectivity");
  });

  it("parses successful backend connectivity", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ status: "healthy", dependencies: {} }), { status: 200 }),
      ),
    );

    const readiness = await fetchReadiness();

    expect(readiness.status).toBe("healthy");
    expect(connectivityPresentation(readiness).label).toBe("Backend connected");
  });

  it("reports backend connectivity failure", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("unavailable", { status: 503 })));

    await expect(fetchReadiness()).rejects.toThrow("HTTP 503");
  });

  it("describes degraded connectivity explicitly", () => {
    const presentation = connectivityPresentation({ status: "degraded", dependencies: {} });

    expect(presentation.label).toBe("Backend connected with limitations");
    expect(presentation.badge).toBe("warning");
  });
});
