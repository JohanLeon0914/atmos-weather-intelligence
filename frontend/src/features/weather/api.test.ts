import { afterEach, describe, expect, it, vi } from "vitest";
import { downloadExport, fetchDashboard, fetchHistory } from "./api";

const city = { id: "city-1", name: "Bogota", country_code: "CO", latitude: "4.7", longitude: "-74.0" };
const observation = {
  id: 17,
  city,
  temperature_c: "20.40",
  humidity_percent: 51,
  wind_speed_mps: "1.40",
  observation_timestamp: "2026-11-26T15:05:00Z",
  ingested_at: "2026-11-26T15:05:01Z",
  provider: "demo",
};

afterEach(() => vi.unstubAllGlobals());

describe("weather API boundary", () => {
  it("normalizes decimal strings in dashboard observations and chart series", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      generated_at: "2026-11-26T15:05:00Z",
      cities: [{
        city,
        latest: observation,
        freshness: { source: "demo", is_stale: false, age_seconds: 1, freshness_ttl_seconds: 300, fallback_reason: null },
        series: [{ timestamp: observation.observation_timestamp, observation_id: 17, temperature_c: "20.40", humidity_percent: "51", wind_speed_mps: "1.40" }],
      }],
    }), { status: 200 })));

    const result = await fetchDashboard([city.id], "2026-11-25T00:00:00Z", "2026-11-26T00:00:00Z", "raw");
    expect(result.cities[0].latest.temperature_c).toBe(20.4);
    expect(result.cities[0].latest.wind_speed_mps).toBe(1.4);
    expect(result.cities[0].series[0].humidity_percent).toBe(51);
  });

  it("normalizes decimal strings in paginated history rows", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ count: 1, next: null, previous: null, results: [observation] }), { status: 200 })));
    const result = await fetchHistory(city.id, "2026-11-25T00:00:00Z", "2026-11-26T00:00:00Z", 1, 20);
    expect(result.results[0].temperature_c).toBe(20.4);
    expect(result.results[0].wind_speed_mps).toBe(1.4);
  });

  it("rejects empty measurement values instead of converting them to zero", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      generated_at: "2026-11-26T15:05:00Z",
      cities: [{
        city,
        latest: { ...observation, temperature_c: "" },
        freshness: { source: "provider", is_stale: false, age_seconds: 1, freshness_ttl_seconds: 300, fallback_reason: null },
        series: [],
      }],
    }), { status: 200 })));
    await expect(fetchDashboard([city.id], "2026-11-25T00:00:00Z", "2026-11-26T00:00:00Z", "raw"))
      .rejects.toMatchObject({ status: 502 });
  });

  it("downloads the backend CSV without conflicting with DRF renderer negotiation", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("observation_id\n17", {
      status: 200,
      headers: { "Content-Disposition": 'attachment; filename="atmos-co-city-1.csv"' },
    }));
    vi.stubGlobal("fetch", fetchMock);
    const result = await downloadExport(city.id, "2026-11-25T00:00:00Z", "2026-11-26T00:00:00Z");
    expect(result.filename).toBe("atmos-co-city-1.csv");
    expect(result.blob.size).toBeGreaterThan(0);
    expect(fetchMock.mock.calls[0][1]).toBeUndefined();
  });
});
