export type City = {
  id: string;
  name: string;
  country_code: string;
  latitude: string;
  longitude: string;
};

export type CityCandidate = {
  candidate_token: string;
  name: string;
  country_code: string;
  latitude: string;
  longitude: string;
  state: string;
};

export type CitySearchResponse = Page<City> & {
  candidates: CityCandidate[];
  geocoding_status: "local_only" | "external" | "cached" | "pending" | "unavailable";
};

export type Observation = {
  id: number;
  city: City;
  temperature_c: number;
  humidity_percent: number;
  wind_speed_mps: number;
  observation_timestamp: string;
  ingested_at: string;
  provider: string;
};

export type Freshness = {
  source: "cache" | "provider" | "demo" | "database_fallback" | string;
  is_stale: boolean;
  age_seconds: number;
  freshness_ttl_seconds: number;
  fallback_reason: string | null;
};

export type WeatherPoint = {
  timestamp: string;
  observation_id?: number;
  temperature_c: number;
  humidity_percent: number;
  wind_speed_mps: number;
};

export type DashboardCity = {
  city: City;
  latest: Observation;
  freshness: Freshness;
  series: WeatherPoint[];
};

export type DashboardResponse = {
  generated_at: string;
  cities: DashboardCity[];
};

export type Page<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code: string | undefined;
    try {
      const payload = await response.json();
      message = payload.error?.message ?? message;
      code = payload.error?.code;
    } catch {
      // Keep a safe generic message when the response is not the documented envelope.
    }
    throw new ApiError(response.status, message, code);
  }
  return response.json() as Promise<T>;
}

function numeric(value: unknown, field: string): number {
  const parsed = typeof value === "number"
    ? value
    : typeof value === "string" && value.trim() !== ""
      ? Number(value)
      : NaN;
  if (!Number.isFinite(parsed)) throw new ApiError(502, `The backend returned invalid ${field} data.`);
  return parsed;
}

function normalizeObservation(value: Observation): Observation {
  return {
    ...value,
    temperature_c: numeric(value.temperature_c, "temperature"),
    humidity_percent: numeric(value.humidity_percent, "humidity"),
    wind_speed_mps: numeric(value.wind_speed_mps, "wind speed"),
  };
}

function normalizeDashboard(value: DashboardResponse): DashboardResponse {
  return {
    ...value,
    cities: value.cities.map((item) => ({
      ...item,
      latest: normalizeObservation(item.latest),
      series: item.series.map((point) => ({
        ...point,
        temperature_c: numeric(point.temperature_c, "temperature"),
        humidity_percent: numeric(point.humidity_percent, "humidity"),
        wind_speed_mps: numeric(point.wind_speed_mps, "wind speed"),
      })),
    })),
  };
}

export async function fetchCities(signal?: AbortSignal, search = ""): Promise<City[]> {
  const params = new URLSearchParams({ page_size: "100" });
  if (search.trim().length >= 2) params.set("search", search.trim());
  const page = await request<Page<City>>(`/api/v1/cities/?${params}`, { signal });
  return page.results;
}

export async function searchCities(
  search: string,
  countryCode = "",
  signal?: AbortSignal,
): Promise<CitySearchResponse> {
  const params = new URLSearchParams({ page_size: "100", search: search.trim() });
  if (countryCode) params.set("country_code", countryCode.toUpperCase());
  return request<CitySearchResponse>(`/api/v1/cities/?${params}`, { signal });
}

export async function resolveCity(candidateToken: string): Promise<{ city: City; created: boolean }> {
  return request("/api/v1/cities/resolve/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ candidate_token: candidateToken }),
  });
}

export async function fetchDashboard(
  cityIds: string[],
  from: string,
  to: string,
  interval: "raw" | "hour",
  signal?: AbortSignal,
): Promise<DashboardResponse> {
  const params = new URLSearchParams({ from, to, interval });
  cityIds.forEach((id) => params.append("city_id", id));
  const payload = await request<DashboardResponse>(`/api/v1/dashboard-data/?${params}`, { signal });
  return normalizeDashboard(payload);
}

export async function fetchHistory(
  cityId: string,
  from: string,
  to: string,
  page: number,
  pageSize: number,
  signal?: AbortSignal,
): Promise<Page<Observation>> {
  const params = new URLSearchParams({
    city_id: cityId,
    from,
    to,
    page: String(page),
    page_size: String(pageSize),
    ordering: "-timestamp",
  });
  const payload = await request<Page<Observation>>(`/api/v1/weather/?${params}`, { signal });
  return { ...payload, results: payload.results.map(normalizeObservation) };
}

export async function refreshCities(cityIds: string[]): Promise<unknown> {
  return request("/api/v1/weather/refresh/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ city_ids: cityIds }),
  });
}

export async function renewMonitoring(cityIds: string[]): Promise<{ lease_seconds: number }> {
  return request("/api/v1/weather/monitor/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ city_ids: cityIds }),
  });
}

export async function downloadExport(
  cityId: string,
  from: string,
  to: string,
): Promise<{ blob: Blob; filename: string }> {
  const params = new URLSearchParams({ city_id: cityId, from, to, ordering: "timestamp" });
  // DRF performs renderer negotiation before reaching the CSV StreamingHttpResponse.
  // Omitting a CSV Accept header lets the endpoint stream its declared text/csv response.
  const response = await fetch(`/api/v1/weather/export/?${params}`);
  if (!response.ok) {
    let message = `Export failed (${response.status})`;
    try {
      const payload = await response.json();
      message = payload.error?.message ?? message;
    } catch {
      // Keep safe generic error.
    }
    throw new ApiError(response.status, message);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] ?? "atmos-weather.csv";
  return { blob: await response.blob(), filename };
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return "Too many requests. Wait a moment and try again.";
    if (error.status === 503) return "A required service is temporarily unavailable.";
    return error.message;
  }
  return "The request could not be completed. Check the connection and try again.";
}
