import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { City, DashboardResponse, Observation, Page } from "./features/weather/api";

const api = vi.hoisted(() => ({
  fetchCities: vi.fn(),
  searchCities: vi.fn(),
  resolveCity: vi.fn(),
  fetchDashboard: vi.fn(),
  fetchHistory: vi.fn(),
  refreshCities: vi.fn(),
  renewMonitoring: vi.fn(),
  downloadExport: vi.fn(),
}));
vi.mock("./features/weather/api", async (load) => ({ ...(await load<typeof import("./features/weather/api")>()), ...api }));
vi.mock("./features/weather/useWeatherSocket", () => ({ useWeatherSocket: () => "connected" }));
vi.mock("./features/agent/AgentAssistant", () => ({ AgentAssistant: () => <div>ATMOS AI test placeholder</div> }));
vi.mock("./features/weather/WeatherChart", () => ({
  WeatherChart: ({ metric, comparison }: { metric: string; comparison?: boolean }) => <div role="img" aria-label={`${comparison ? "Current" : "Historical"} ${metric} chart`} />,
}));

const cityA: City = { id: "00000000-0000-4000-8000-000000000001", name: "Bogota", country_code: "CO", latitude: "4.7110", longitude: "-74.0721" };
const cityB: City = { id: "00000000-0000-4000-8000-000000000002", name: "Quito", country_code: "EC", latitude: "-0.1807", longitude: "-78.4678" };
const observation = (city: City, id: number, temperature: number): Observation => ({
  id, city, temperature_c: temperature, humidity_percent: 62, wind_speed_mps: 2.4,
  observation_timestamp: new Date(Date.now() - 60_000).toISOString(), ingested_at: new Date().toISOString(), provider: "demo",
});
const dashboard: DashboardResponse = {
  generated_at: new Date().toISOString(),
  cities: [cityA, cityB].map((city, index) => ({
    city,
    latest: observation(city, index + 1, 18.2 + index),
    freshness: { source: "demo", is_stale: false, age_seconds: 60, freshness_ttl_seconds: 300, fallback_reason: null },
    series: [{ timestamp: new Date(Date.now() - 60_000).toISOString(), observation_id: index + 1, temperature_c: 18 + index, humidity_percent: 62, wind_speed_mps: 2.4 }],
  })),
};
const history: Page<Observation> = { count: 42, next: "/api/v1/weather/?page=2", previous: null, results: [observation(cityA, 1, 18.2)] };

function renderApp() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={queryClient}><App /></QueryClientProvider>);
}

describe("Weather dashboard", () => {
  beforeEach(() => {
    api.fetchCities.mockResolvedValue([cityA, cityB]);
    api.searchCities.mockResolvedValue({ count: 0, next: null, previous: null, results: [], candidates: [], geocoding_status: "local_only" });
    api.resolveCity.mockResolvedValue({ city: { id: "00000000-0000-4000-8000-000000000003", name: "Berlin", country_code: "DE", latitude: "52.520000", longitude: "13.405000" }, created: true });
    api.fetchDashboard.mockResolvedValue(dashboard);
    api.fetchHistory.mockResolvedValue(history);
    api.refreshCities.mockResolvedValue({ results: [] });
    api.renewMonitoring.mockResolvedValue({ lease_seconds: 1800 });
    api.downloadExport.mockResolvedValue({ blob: new Blob(["weather"]), filename: "atmos.csv" });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ status: "healthy", dependencies: {} }), { status: 200 })));
  });

  it("loads backend cities and displays two labeled demo observations and data-driven chart sections", async () => {
    renderApp();
    expect(await screen.findByText("Bogota")).toBeTruthy();
    expect(screen.getByText("Quito")).toBeTruthy();
    expect(screen.getAllByText("Synthetic demo").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("18.2")).toBeTruthy();
    expect(screen.getByText("Temperature trend")).toBeTruthy();
    expect(screen.getByText("Humidity trend")).toBeTruthy();
    expect(screen.getByText("Wind speed trend")).toBeTruthy();
    expect(api.fetchDashboard).toHaveBeenCalledWith([cityA.id, cityB.id], expect.any(String), expect.any(String), "raw", expect.anything());
  });

  it("does not show synthetic conditions before the API returns data", async () => {
    api.fetchDashboard.mockImplementation(() => new Promise(() => undefined));
    renderApp();
    expect(await screen.findByRole("heading", { name: "Current conditions" })).toBeTruthy();
    expect(screen.queryByText("18.2")).toBeNull();
    expect(screen.queryByText("Synthetic demo")).toBeNull();
  });

  it("labels fallback observations as stale instead of current", async () => {
    api.fetchDashboard.mockResolvedValueOnce({
      ...dashboard,
      cities: dashboard.cities.map((city) => ({ ...city, freshness: { ...city.freshness, source: "database_fallback", is_stale: true, fallback_reason: "provider_timeout" } })),
    });
    renderApp();
    expect(await screen.findAllByText("Stale observation")).toHaveLength(2);
    expect(screen.getAllByText("Database fallback")).toHaveLength(2);
    expect(screen.getAllByText("Provider fallback")).toHaveLength(2);
  });

  it("uses backend pagination and sends page size changes to the server", async () => {
    renderApp();
    await screen.findByText("18.2 °C");
    const next = screen.getByTitle("Next Page");
    await userEvent.click(next);
    await waitFor(() => expect(api.fetchHistory).toHaveBeenCalledWith(cityA.id, expect.any(String), expect.any(String), 1, 20, expect.anything()));
    const pageSize = screen.getByRole("combobox", { name: "Rows per page" });
    await userEvent.click(pageSize);
    await userEvent.click(await screen.findByText("50 / page"));
    await waitFor(() => expect(api.fetchHistory).toHaveBeenLastCalledWith(cityA.id, expect.any(String), expect.any(String), 1, 50, expect.anything()));
  });

  it("changes the dashboard time window through backend queries", async () => {
    renderApp();
    await screen.findByText("Bogota");
    await userEvent.click(screen.getByRole("combobox", { name: "Historical window" }));
    await userEvent.click(await screen.findByText(/Last 7 days/));
    await waitFor(() => expect(api.fetchDashboard).toHaveBeenLastCalledWith([cityA.id, cityB.id], expect.any(String), expect.any(String), "hour", expect.anything()));
  });

  it("shows a safe export error returned by the API", async () => {
    api.downloadExport.mockRejectedValueOnce(new Error("Export exceeds configured limit"));
    renderApp();
    await screen.findByText("18.2 °C");
    await userEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
    expect(await screen.findByText("The request could not be completed. Check the connection and try again.")).toBeTruthy();
  });

  it("submits a manual refresh once and reconciles through the backend query", async () => {
    renderApp();
    await screen.findByText("18.2 °C");
    const button = screen.getByRole("button", { name: /Refresh cities/ });
    await userEvent.click(button);
    await waitFor(() => expect(api.refreshCities).toHaveBeenCalledTimes(1));
    expect(api.refreshCities).toHaveBeenCalledWith([cityA.id, cityB.id]);
  });

  it("renews monitoring leases for exactly the selected canonical city pair", async () => {
    renderApp();
    await screen.findByText("18.2 °C");
    await waitFor(() => expect(api.renewMonitoring).toHaveBeenCalledWith([cityA.id, cityB.id]));
  });

  it("does not select the same city twice", async () => {
    renderApp();
    await screen.findByText("18.2 °C");
    const cityASelect = screen.getByRole("combobox", { name: "Select city A" });
    await userEvent.click(cityASelect);
    const option = within(document.body).getByRole("option", { name: "Quito, EC" });
    await userEvent.click(option);
    expect(api.fetchDashboard.mock.calls.at(-1)?.[0]).toEqual([cityA.id, cityB.id]);
  });

  it("shows an explicit empty city catalog", async () => {
    api.fetchCities.mockResolvedValueOnce([]);
    renderApp();
    await waitFor(() => expect(screen.getByText(/no cities are available/i)).toBeTruthy());
  });

  it("debounces discovery and persists an external city only after selecting its candidate", async () => {
    const berlin: City = { id: "00000000-0000-4000-8000-000000000003", name: "Berlin", country_code: "DE", latitude: "52.520000", longitude: "13.405000" };
    api.searchCities.mockResolvedValue({
      count: 0, next: null, previous: null, results: [], geocoding_status: "external",
      candidates: [{ candidate_token: "signed-berlin-candidate-token", name: "Berlin", country_code: "DE", latitude: "52.520000", longitude: "13.405000", state: "" }],
    });
    api.resolveCity.mockResolvedValue({ city: berlin, created: true });
    renderApp();
    await screen.findByText("Bogota");
    const select = screen.getByRole("combobox", { name: "Select city A" });
    await userEvent.click(select);
    await userEvent.type(select, "Berlin");
    await waitFor(() => expect(api.searchCities).toHaveBeenCalledWith("Berlin", "", expect.anything()), { timeout: 3000 });
    const candidate = await screen.findByText(/Berlin, DE.*add city/i);
    expect(api.resolveCity).not.toHaveBeenCalled();
    await userEvent.click(candidate);
    await waitFor(() => expect(api.resolveCity).toHaveBeenCalledWith("signed-berlin-candidate-token"));
    await waitFor(() => expect(api.fetchDashboard).toHaveBeenLastCalledWith([berlin.id, cityB.id], expect.any(String), expect.any(String), "raw", expect.anything()));
  });

});
