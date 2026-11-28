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

Purpose: search/select canonical cities. Query: `search` (trimmed 2-100 chars), optional ISO `country_code`, `page`, `page_size`. Search is accent/case/whitespace normalized and starts with the local catalog. Results contain UUID, name, country, coordinates; never provider credentials. Response includes `{count,next,previous,results,candidates,geocoding_status}`. In demo mode candidates are always empty and geocoding status is `local_only`. With `WEATHER_PROVIDER=openweather` and a configured key, OpenWeather Direct Geocoding may add at most five external candidates; candidates are signed, expire after ten minutes, and are not persisted during search. Status is one of `local_only|external|cached|pending|unavailable`. A 10/minute search throttle, fixed provider endpoint, 3-second timeout, 10-minute result cache and Redis in-flight key protect the upstream quota. If Redis/cache is unavailable, search returns local results and does not call geocoding. Validation errors are 400; over-limit requests are 429; provider failure is represented as `geocoding_status=unavailable` while preserving local results.

Example external candidate:

```json
{
  "count": 0,
  "next": null,
  "previous": null,
  "results": [],
  "candidates": [{
    "candidate_token": "short-lived-signed-token",
    "name": "Berlin",
    "country_code": "DE",
    "latitude": "52.520000",
    "longitude": "13.405000",
    "state": ""
  }],
  "geocoding_status": "external"
}
```

### `POST /api/v1/cities/resolve/`

Purpose: persist a city only after the user explicitly selects a geocoding candidate. Request body: `{"candidate_token":"..."}`. Tokens are signed by the backend and expire after ten minutes; arbitrary coordinates, URLs, or provider IDs are not accepted. The service reuses a canonical city when name/country and coordinates identify the same place, otherwise inserts it under the database canonical-coordinate uniqueness constraint. Response is `{city,created}` with HTTP 201 for a new city or 200 for a reused one. Invalid/expired tokens return a safe 400 error; uniqueness races resolve to the canonical row.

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

Uses PostgreSQL, not external provider/cache, because it is historical truth. Rows are filtered by the configured `WEATHER_PROVIDER`; a demo observation is not returned when the application is configured for OpenWeather, and vice versa. Future agent tools must apply the same configured-provider filter. When the last successful OpenWeather fetch is inside `OPENWEATHER_MIN_REFRESH_INTERVAL_SECONDS` (default 600 seconds), explicit or scheduled refresh reuses the persisted row with `source=provider_cooldown`; age/freshness still comes from the observation timestamp, so this may correctly be stale. ORM filtering and indexed ordering; invalid city/range/page is 400, inaccessible/unknown city is 404. Payload/page bounds apply.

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

Connection requires an allowed origin; public cloud deployments require authentication. Client sends at most the configured number of canonical city subscriptions (default two):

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

Errors use `weather.error.v1` with safe `code`, never secrets. Supported codes include `invalid_json`, `invalid_message`, `unsupported_message`, `invalid_city_ids`, `city_not_found`, `subscription_limit_exceeded`, `message_too_large`, `binary_messages_unsupported`, and `rate_limited`. Oversized and rate-abusive clients close with 4409/4429. Disconnect removes every group membership.

Unsubscribe uses `{"type":"weather.unsubscribe.v1","schema_version":1,"city_ids":["..."]}` and returns `weather.unsubscribed.v1`. Acknowledgements confirm group membership only; they do not replay events missed before subscription or during disconnect.

The frontend deduplicates `event_id` and `observation_id`, does not replace a newer observation with an older timestamp/id, coalesces query invalidations, and regards payload as a hint. On reconnect it uses capped exponential backoff/jitter, resubscribes, then refetches latest dashboard state and bounded history from REST. There is no replay cursor or delivery guarantee.

### `POST /api/v1/weather/monitor/`

Activates or renews a bounded monitoring lease for one or two city UUIDs without contacting a provider. Returns 200 with lease entries and duration; Redis unavailable returns safe 503 `dependency_unavailable`, while the global cap returns 409 `monitoring_limit_exceeded`. Renewal never refreshes weather. WebSocket subscription activates the same lease best-effort.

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

Implemented behavior: exactly one of `city_id` or `city_name` is required; `country_code` is allowed only with a name. Dates may be omitted together for bounded latest-history lookup; otherwise both must be present and timezone-aware. `order` is `asc|desc`. Results can be `clarification_required` and include canonical city candidates if a name is ambiguous. Every tool query filters by configured provider, so demo and real rows cannot mix. Statistics use database aggregation and round to two decimals with decimal `ROUND_HALF_UP`; average is over stored observations, not time-weighted.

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

Requires exactly two distinct city names and the same metric/operation allowlists. Backend returns per-city values/counts and deterministic signed difference (city 1 minus city 2) only when both have data. Otherwise status is `no_data` with per-city availability and null difference; the assistant abstains.

## Conversation REST contracts (implemented in Phase 5)

All endpoints use same-origin Django session cookies and CSRF tokens for mutations. Conversation UUIDs alone do not authorize access; every operation is filtered by a salted HMAC of the session key. Messages are limited to 4,000 characters, bodies to 8 KiB, and pages to 1-50 (default 50). Tool traces expose only validated arguments, sanitized results/evidence, status and duration; hidden reasoning and raw provider errors are excluded.

- `GET /api/v1/conversations/`: returns `{count,next,previous,results,agent,csrf_token}`. `agent.status` is `available|unavailable`; no provider call occurs.
- `POST /api/v1/conversations/`: optional `{title}` (1-120 chars), creates session-owned conversation (201); unknown fields/invalid title return 400.
- `GET /api/v1/conversations/{uuid}/messages/`: chronological messages and safe run/tool summaries. Foreign/nonexistent UUID returns 404.
- `POST /api/v1/conversations/{uuid}/messages/`: `{content,client_message_id}` with UUID idempotency key. New completed result returns 201; persisted failed run returns 503; duplicate completed submission replays with 200; active overlap returns 409; invalid input 400; rate cap 429; unavailable rate-limit dependency 503.

The response has `user_message`, `assistant_message`, `run`, and `replayed`. `run` includes status, configured model, bounded iterations, duration, safe error category, token usage only when provided by LiteLLM, and sanitized tool traces. Missing credentials produce `llm_not_configured`; production does not fall back to a fake/scripted model.

## Cache behavior summary

Only current/latest weather paths use Redis key `weather:latest:v1:{city_uuid}` with default 300-second TTL and a versioned, validated payload. History, exports, and agent tools query PostgreSQL. Cache miss/stale/corruption falls through; Redis errors are logged and bypassed. Successful new persistence updates cache best-effort. Immutable history means no broad invalidation; key versioning supports schema change. A refresh-lock key `weather:refresh-lock:v1:{city_uuid}` has a short TTL and ownership token for safe release.

