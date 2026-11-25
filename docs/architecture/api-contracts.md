# API, WebSocket, and Agent Tool Contracts

## Conventions

- Base REST path: `/api/v1/`; JSON uses snake_case; timestamps are RFC 3339 UTC (`Z`).
- The PDF's `/weather/` and `/dashboard-data/` map to `/api/v1/weather/` and `/api/v1/dashboard-data/` without loss of functionality.
- All list ordering is deterministic. Unknown parameters are rejected. Request IDs are returned in `X-Request-ID` and errors.
- Browser state-changing requests use SameSite session/CSRF protections and restricted CORS. Cloud access requires authentication for HTTP and WSS.
- Default page size 20, maximum 100. Approved configurable limits are 31 days for history/dashboard and 90 days/50,000 rows for CSV export.

### Common observation

```json
{
  "id": 142,
  "city": {"id": "d6c8...", "name": "Bogota", "country_code": "CO"},
  "temperature_c": 16.4,
  "humidity_percent": 72,
  "wind_speed_mps": 2.8,
  "observation_timestamp": "2026-11-24T18:00:00Z",
  "ingested_at": "2026-11-24T18:00:03Z",
  "provider": "openweather"
}
```

### Common freshness envelope

```json
{
  "source": "database_fallback",
  "is_stale": true,
  "age_seconds": 812,
  "freshness_ttl_seconds": 300,
  "fallback_reason": "provider_timeout"
}
```

### Error format

```json
{
  "error": {
    "code": "invalid_parameter",
    "message": "The request contains invalid parameters.",
    "details": [{"field": "from", "code": "invalid_datetime"}],
    "request_id": "01J..."
  }
}
```

Safe codes include `invalid_parameter` (400), `csrf_failed` (403), `not_found` (404), `method_not_allowed` (405), `conflict` (409), `rate_limited` (429 with `Retry-After`), `weather_data_unavailable` (503), `dependency_unavailable` (503), and `internal_error` (500). Messages reveal no stack trace/provider secret. Validation details are structured and bounded.

## REST endpoints

### `GET /api/v1/cities/`

Purpose: search/select canonical cities. Query: `search` (trimmed 2-100 chars), optional `country_code`, `page`, `page_size`. Results contain UUID, name, country, coordinates; never provider credentials. Response uses `{count,next,previous,results}`. Rate limit prevents enumeration/provider abuse. Initial implementation searches persisted/demo catalog only; provider geocoding, if added, is explicit and cached.

### `GET /api/v1/weather/`

Purpose: authoritative history table.

Query:

- `city_id` UUID (single city; required unless a safely bounded default is approved).
- `from`, `to` RFC 3339; `from <= to`; maximum 31 days.
- `page >= 1`; `page_size` 1-100 (default 20).
- `ordering`: `timestamp` or `-timestamp` only; secondary `id` is automatic.

Response:

```json
{
  "count": 48,
  "next": "/api/v1/weather/?city_id=d6c8...&page=2",
  "previous": null,
  "results": [{"id": 142, "city": {}, "temperature_c": 16.4, "humidity_percent": 72, "wind_speed_mps": 2.8, "observation_timestamp": "2026-11-24T18:00:00Z", "ingested_at": "2026-11-24T18:00:03Z", "provider": "openweather"}]
}
```

Uses PostgreSQL, not external provider/cache, because it is historical truth. ORM filtering and indexed ordering; invalid city/range/page is 400, inaccessible/unknown city is 404. Payload/page bounds apply.

### `GET /api/v1/dashboard-data/`

Purpose: one optimized request for current cards plus bounded comparison series for exactly two cities.

Query: repeated `city_id` exactly twice, distinct valid UUIDs; optional `from`/`to` (default last 24h, max 31 days); `interval` in allowlist `raw|hour` (raw is capped/downsampled deterministically when necessary). Maximum 1,000 points total.

```json
{
  "generated_at": "2026-11-24T18:00:04Z",
  "cities": [
    {
      "city": {"id": "d6c8...", "name": "Bogota", "country_code": "CO"},
      "latest": {"id": 142, "temperature_c": 16.4, "humidity_percent": 72, "wind_speed_mps": 2.8, "observation_timestamp": "2026-11-24T18:00:00Z"},
      "freshness": {"source": "cache", "is_stale": false, "age_seconds": 4, "freshness_ttl_seconds": 300, "fallback_reason": null},
      "series": [{"timestamp": "2026-11-24T18:00:00Z", "temperature_c": 16.4, "humidity_percent": 72, "wind_speed_mps": 2.8, "observation_id": 142}]
    }
  ]
}
```

The endpoint never triggers one provider call per chart point. It resolves latest values through one service invocation per selected city (bounded at two) and performs batched history queries/aggregations using `city_id__in`, indexed ranges, and `select_related`; query-count tests prevent N+1. Short private/no-store browser semantics are preferred because freshness is managed in Redis/service responses.

### `POST /api/v1/weather/refresh/`

Purpose: explicitly request refresh for one or two selected cities and mark bounded monitoring interest.

```json
{"city_ids": ["d6c8...", "52a1..."]}
```

Returns 200 with one result per city (observation + freshness/source) when completed synchronously; 207 is avoided. If asynchronous refresh is later chosen, returns 202 with status IDs and must be documented before change. Partial failures are represented per item with safe codes. CSRF/session ownership, strict size (1-2 distinct UUIDs), rate limit, provider quota/concurrency lock, and timeout budget apply. Cache hit may avoid provider access. Unknown city 404; no data/provider failure 503 for that item.

### `GET /api/v1/weather/export/`

Purpose: download historical CSV using exactly the applicable `city_id`, `from`, `to`, and `ordering` filters from history. Requires a city and bounded range (max 90 days and 50,000 rows). A range over the configured maximum returns HTTP 400 `range_limit_exceeded`; a valid range whose result would exceed the row cap returns HTTP 400 `export_row_limit_exceeded`. Details include the applicable safe numeric limit. Data is never silently truncated.

Response: streamed `text/csv; charset=utf-8`, attachment filename with safe ASCII components. Columns: observation_id, city_id, city_name, country_code, temperature_c, humidity_percent, wind_speed_mps, observation_timestamp, ingested_at, provider. Values beginning (after optional whitespace) with `=`, `+`, `-`, or `@` are prefixed with `'`; fields use standards-compliant quoting. ORM parameters, iterator/chunking, export rate limit, request timeout, and audit metadata apply.

### Conversations

`GET /api/v1/conversations/` returns only conversations owned by the current anonymous/authenticated session, newest first, paginated. `POST /api/v1/conversations/` accepts optional `title` (1-120 safe text chars) and returns 201.

```json
{"id": "8af...", "title": "Bogota weather", "created_at": "...", "updated_at": "..."}
```

`GET /api/v1/conversations/{id}/messages/` returns session-owned messages plus safe run/tool summaries, paginated chronologically. A foreign ID returns 404 (not 403, avoiding enumeration).

`POST /api/v1/conversations/{id}/messages/` accepts:

```json
{"content": "What was the average temperature in Bogota yesterday?", "client_message_id": "9ca..."}
```

Content is 1-4,000 characters. `client_message_id` is session/conversation-idempotent. Returns 201 with user message, assistant message or clarification/abstention, run status, and sanitized tool evidence. The initial version is non-streaming. Rate, concurrent-run, total timeout/token/tool-iteration limits apply. LLM/tool failure is a visible safe result and persisted run status, not a fabricated assistant claim.

```json
{
  "user_message": {"id": "...", "role": "user", "content": "..."},
  "assistant_message": {"id": "...", "role": "assistant", "content": "No matching observations were found."},
  "run": {"id": "...", "status": "completed", "model": "configured-model", "tools": [{"name": "calcular_estadistica", "status": "succeeded", "evidence": {"city_id": "d6c8...", "observation_count": 0}}]}
}
```

### Health

- `GET /health/live/`: 200 if process/event loop can answer; no downstream network checks.
- `GET /health/ready/`: bounded PostgreSQL and Redis checks. Both healthy returns HTTP 200 `healthy`; PostgreSQL healthy with Redis unavailable returns HTTP 200 `degraded` plus limitation codes; PostgreSQL unavailable returns HTTP 503 `unavailable`. Weather and LLM providers are not checked and never gate readiness. No secret, host, connection string, or raw exception details are returned.

## WebSocket `/ws/weather/`

Connection requires an allowed origin and the same anonymous/authenticated session boundary; cloud requires authentication. Client sends at most two canonical city subscriptions:

```json
{"type": "weather.subscribe.v1", "schema_version": 1, "city_ids": ["d6c8...", "52a1..."]}
```

Server acknowledgement:

```json
{"type": "weather.subscribed.v1", "schema_version": 1, "city_ids": ["d6c8...", "52a1..."], "event_timestamp": "2026-11-24T18:00:04Z"}
```

Created event:

```json
{
  "type": "weather.observation.created.v1",
  "schema_version": 1,
  "event_id": "01J...",
  "city_id": "d6c8...",
  "observation_id": 142,
  "observation_timestamp": "2026-11-24T18:00:00Z",
  "event_timestamp": "2026-11-24T18:00:03Z",
  "payload": {"temperature_c": 16.4, "humidity_percent": 72, "wind_speed_mps": 2.8, "provider": "openweather"}
}
```

Errors use `weather.error.v1` with safe `code` and optional request correlation, never secrets. Invalid payload, >2 IDs, inaccessible IDs, oversized frames, or message-rate violations cause error and, for abuse, close with a documented 4xxx code. Server ping/idle policy is bounded.

The frontend deduplicates `event_id` and `observation_id`, does not replace a newer observation with an older timestamp/id, coalesces query invalidations, and regards payload as a hint. On reconnect it uses capped exponential backoff/jitter, resubscribes, then refetches REST state. There is no replay cursor or delivery guarantee.

## Typed agent tool contracts

All tools are server-registered, Pydantic-validated, session-independent read-only commands over persisted `WeatherData`. Date ranges are UTC and maximum 31 days; tool results are bounded/sanitized and include evidence. No cache/provider call, SQL text, shell, URL, or dynamic code is accepted.

### `consultar_clima`

```json
{
  "city_id": "d6c8...",
  "from_timestamp": "2026-11-23T00:00:00Z",
  "to_timestamp": "2026-11-24T00:00:00Z",
  "limit": 20,
  "order": "desc"
}
```

`city_id` is required; dates are optional only when the user clearly asks for latest data, in which case a documented latest/bounded default applies. `limit` 1-100. Result status is `ok`, `no_data`, or `error`; rows include IDs, city, measurement timestamp and normalized metrics. Evidence includes canonical filters, returned/total bounded count, and observation IDs. Missing/ambiguous city/date produces a clarification requirement, not guessed arguments.

### `calcular_estadistica`

```json
{
  "city_id": "d6c8...",
  "metric": "temperature_c",
  "operation": "average",
  "from_timestamp": "2026-11-23T00:00:00Z",
  "to_timestamp": "2026-11-24T00:00:00Z"
}
```

Allowlisted metrics: `temperature_c`, `humidity_percent`, `wind_speed_mps`; operations: `average`, `minimum`, `maximum`. Backend/database performs deterministic aggregation and defined decimal rounding. Result includes value/unit, observation count, canonical city/filters, and (for extrema) evidence observation IDs. Zero rows returns `no_data`, never zero.

### `comparar_ciudades` (optional third tool)

```json
{
  "city_ids": ["d6c8...", "52a1..."],
  "metric": "temperature_c",
  "operation": "average",
  "from_timestamp": "2026-11-23T00:00:00Z",
  "to_timestamp": "2026-11-24T00:00:00Z"
}
```

Requires exactly two distinct cities and the same metric/operation allowlists. Backend returns per-city values/counts and deterministic signed/absolute difference only when both have data. Otherwise status is `no_data` with per-city availability; the LLM must abstain from comparison.

## Cache behavior summary

Only current/latest weather paths use Redis key `weather:latest:v1:{city_uuid}` with default 300-second TTL and a versioned, validated payload. History, exports, and agent tools query PostgreSQL. Cache miss/stale/corruption falls through; Redis errors are logged and bypassed. Successful new persistence updates cache best-effort. Immutable history means no broad invalidation; key versioning supports schema change. A refresh-lock key `weather:refresh-lock:v1:{city_uuid}` has a short TTL and ownership token for safe release.

