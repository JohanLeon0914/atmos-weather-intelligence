# ATMOS - Weather Intelligence Platform

ATMOS is a real-time weather analytics and grounded AI assistant technical assessment. The repository contains the weather data engine, real-time backend, responsive dashboard, and Phase 5 ATMOS AI implementation.

> Status: Phases 0-5 are implemented and locally verified. Phase 6 deterministic checks passed; Phase 6.2 verified bounded live Groq/OpenWeather integration locally, but live evaluation scoring remains incomplete. The PostgreSQL outage/recovery check was completed in Phase 6.1.

Phase 4 verification completed locally on 2026-11-26. The actual Docker Compose demo stack, browser dashboard, API flows, CSV export, WebSocket reconnection, and Redis/PostgreSQL failure recovery were exercised. Remote GitHub Actions remains unverified.

## Implemented functionality

- Django 5.2/DRF ASGI project configured for PostgreSQL, Redis cache, Channels, and Celery.
- `GET /health/live/` process liveness endpoint.
- `GET /health/ready/` with healthy, Redis-degraded, and PostgreSQL-unavailable semantics.
- React/Vite/TypeScript/Ant Design dashboard using TanStack Query and Apache ECharts, backed by real city, dashboard, history, monitoring, refresh, export, and readiness APIs.
- Six long-running Compose services: frontend, backend, PostgreSQL, Redis, Celery worker, and Celery Beat, plus a one-shot migration service.
- Reproducible Python/npm manifests, foundation tests, lint/type/build scripts, and GitHub Actions CI.
- Explicit credential-free startup through deterministic weather demo mode; synthetic provenance is always visible.
- Canonical `City` and immutable `WeatherData` persistence with database constraints and indexes.
- Explicit deterministic demo provider and configurable OpenWeather adapter with bounded retries/error mapping.
- Redis cache-aside current weather with PostgreSQL fallback and truthful freshness/provenance.
- Versioned city, history, two-city dashboard, refresh, and bounded CSV export APIs.
- Redis distributed refresh locks and expiring, globally bounded city monitoring leases.
- Celery Beat dispatch and worker refresh using the same weather service.
- Post-commit, versioned Channels events and validated `/ws/weather/` city subscriptions.
- Two-city current condition cards, historical temperature/humidity/wind charts, latest metric comparison, backend pagination and date/city filters.
- WebSocket subscribe/reconnect/resubscribe/reconcile flow with bounded jittered backoff and REST polling while disconnected.
- Periodic monitoring lease renewal, manual backend refresh, filtered backend CSV download, and explicit degraded/demo/stale/fallback labels.
- Idempotently seeded 12-city catalog: Bogotá, Cúcuta, Medellín, Cali, Bucaramanga, New York, Miami, London, Madrid, Paris, Tokyo, and Buenos Aires.
- Bounded OpenWeather geocoding discovery when and only when OpenWeather is configured; city candidates are not persisted until explicitly selected. Demo mode searches the local catalog only.
- Deterministic time-, city-, and local-solar-time-sensitive synthetic measurements with explicit `demo` provenance, plus an opt-in bounded historical generator.
- Persistent, anonymous-session-isolated ATMOS AI conversations with bounded LiteLLM orchestration and an explicit unavailable state when no LLM credential is configured.
- Three read-only Pydantic tools for persisted observation lookup, deterministic database statistics, and two-city comparisons, with sanitized tool traces and evidence.
- Phase 6 adds a 20-case bilingual, isolated agent evaluation dataset and deterministic/live runner. The latest deterministic integration run passed all 20 cases; these results do not measure live model quality. See [evaluation guide](evaluations/README.md).

## Prerequisites

- Docker Engine with Docker Compose v2.24 or newer.
- For running checks outside containers: Python 3.12 with uv 0.9.11, and Node.js 22.14 with npm.

The application containers pin their own Python and Node runtimes, so host Python/Node are not required for normal Compose startup.

## Start locally

No `.env` file or external credentials are required for the foundation:

```bash
docker compose up
```

To override safe defaults:

```bash
cp .env.example .env
docker compose up
```

The one-shot `migrate` service waits for PostgreSQL, applies migrations exactly once, and must complete successfully before backend, worker, and Beat start. Frontend waits for a healthy backend. PostgreSQL and Redis have persistent named volumes and are not exposed on host ports.

## Local URLs

- Application: http://localhost:5173
- Backend: http://localhost:8000
- Liveness: http://localhost:8000/health/live/
- Readiness: http://localhost:8000/health/ready/

Browser API requests use relative same-origin paths. During development, Vite proxies `/health`, `/api`, and WebSocket `/ws` to `VITE_PROXY_TARGET`; inside Compose that target is `http://backend:8000`, while the browser only accesses `localhost:5173`.

## Health behavior

| PostgreSQL | Redis | HTTP | Status | Operational meaning |
|---|---|---:|---|---|
| Available | Available | 200 | `healthy` | Foundation dependencies available |
| Available | Unavailable | 200 | `degraded` | Database REST remains possible; cache, cross-instance WebSockets, Redis-broker jobs, locks, and monitoring leases are limited |
| Unavailable | Any | 503 | `unavailable` | Authoritative data operations cannot run |

Liveness never checks external services. Readiness never checks OpenWeather or an LLM and returns no connection strings, credentials, or raw exceptions.

## Environment configuration

`.env.example` documents Django/security, PostgreSQL, Redis/Celery, frontend ports/proxy, weather/provider controls, approved TTL/range/lease limits, LLM model/execution bounds, and logging. Local defaults are intentionally non-secret. `ATMOS_ENV=production` requires an injected `DJANGO_SECRET_KEY`; real provider/LLM credentials must use secret injection and must never be committed.

`WEATHER_PROVIDER=demo` explicitly enables deterministic synthetic observations labelled `source=demo`; it never masquerades as OpenWeather and is never selected as an automatic fallback. `WEATHER_PROVIDER=openweather` requires `OPENWEATHER_API_KEY`. A blank `GEMINI_API_KEY` leaves ATMOS AI explicitly unavailable; production never substitutes a fake/scripted LLM. Deterministic fake gateways are injected only by automated tests.

ATMOS AI uses the configured `LLM_MODEL` with LiteLLM; no request is made without the matching provider credential. Gemini and Vertex AI configurations remain supported; the local verified model is `groq/openai/gpt-oss-120b`. See [agent architecture](docs/architecture/agent-architecture.md), [API contracts](docs/architecture/api-contracts.md), and [initial deterministic cases](evaluations/phase5-agent-cases.json).

Gemini API mode reads `GEMINI_API_KEY` and `LLM_MODEL=gemini/<tool-calling-model>`. The checked-in example defaults to `gemini/gemini-2.5-flash`; after backend recreation, the local conversations endpoint reported `gemini/gemini-3.5-flash`. Google's model guide lists function calling for Gemini 3.5 Flash, and LiteLLM documents the `gemini/` prefix with `GEMINI_API_KEY`; actual key/model access and quota still need a smoke test. Vertex AI mode instead uses `LLM_MODEL=vertex_ai/<model>` and Google application credentials or project/location variables. Never put provider keys in Vite variables. The only client-facing signal is backend availability. See the [LiteLLM Gemini provider](https://docs.litellm.ai/docs/providers/gemini) and [Gemini 3.5 Flash function-calling guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-3-5-flash).

To use the real weather provider, set `WEATHER_PROVIDER=openweather` and `OPENWEATHER_API_KEY=<your key>` in the ignored root `.env`, then recreate the backend. There is no automatic switch to demo if OpenWeather fails. Demo observations stay labelled and are excluded from current-provider history, dashboard series, and CSV when OpenWeather is selected. A single bounded Current Weather smoke after key rotation succeeded on 2026-11-26 and persisted a real OpenWeather observation; see the [Phase 6.2 report](evaluations/reports/phase6.2-live-integration-20261126.md).

OpenWeather Direct Geocoding is used only for searches in real-provider mode. The adapter uses the fixed `https://api.openweathermap.org/geo/1.0/direct` endpoint, a 3-second timeout, maximum five candidates, 10-minute Redis result cache, a 10/minute search throttle, and a Redis in-flight key. If Redis is unavailable, external geocoding is skipped; local catalog results remain usable. Selecting a signed candidate explicitly creates or reuses its canonical city. In the selector, search by city name or `City, CC` (for example, `London, GB`).

Quota/terms check (2026-11-26): OpenWeather's published free tier lists geocoding and current weather access, with published limits of 60 calls/minute and 1 million calls/month; actual limits depend on the account/subscription and can change. Usage is aggregated across API keys and subscribed products at account level. OpenWeather recommends no more than one current-weather request per location per 10 minutes. The local scheduler may tick every 300 seconds, but successful OpenWeather observations have a configurable 600-second per-city minimum refresh interval (`OPENWEATHER_MIN_REFRESH_INTERVAL_SECONDS`); recent persisted data is reused during this interval, with freshness still calculated from the provider observation timestamp. The adapter uses the documented free endpoint `api.openweathermap.org/data/2.5/weather` with coordinates, `appid`, and metric units. The OpenWeather account dashboard remains authoritative for the configured key's actual limits. References: [Geocoding API](https://openweathermap.org/api/geocoding-api), [pricing](https://openweathermap.org/price), [API key usage guidance](https://openweathermap.org/appid), and [Current Weather API endpoint and parameters](https://openweathermap.org/api/current).

**Provider budget and monitoring.** OpenWeather uses a minimum 600-second interval per city and atomic Redis accounting for current weather, retries, and uncached geocoding. The 30 attempts per minute and 10,000 per month limits block further calls when reached or when Redis is unavailable. This deployment's budget excludes other consumers of the same account. `OPENWEATHER_PERMANENT_CITY_IDS` accepts up to 12 comma-separated canonical UUIDs. The dispatcher merges these cities with active leases and dispatches each city once per batch. After Free-plan confirmation, local scheduled collection was enabled for Bogotá, Cúcuta, Bucaramanga, London, New York, and Tokyo. At six successful refreshes every ten minutes, the monthly cap could be reached in around twelve days even before retries and leased cities.

Synthetic history is an explicit optional backfill and is not created on startup:

```bash
docker compose exec backend python manage.py generate_demo_history --days 7 --interval-minutes 60
```

The command accepts 1-7 days, 5-1440 minute intervals, and at most 20 selected demo city IDs (`--city-id` may be repeated). Re-running it does not overwrite existing rows; it creates no OpenWeather rows and intentionally emits no live WebSocket events for historical backfill.

Weather units are Celsius, humidity percent, and metres per second. Provider timestamps are UTC measurement times; `ingested_at` is separate. Freshness is computed from measurement time, never reset by a cache hit. The cache key is `weather:latest:v1:{provider}:{city_uuid}` with a default 300-second TTL.

## Weather API

- `GET /api/v1/cities/` — persisted/demo catalog search.
- `POST /api/v1/cities/resolve/` — explicitly persist/reuse a selected, signed geocoding candidate.
- `GET /api/v1/weather/` — database history with `city_id`, RFC 3339 `from`/`to`, ordering, and pagination.
- `GET /api/v1/dashboard-data/?city_id=...&city_id=...` — current data plus bounded series for exactly two cities.
- `POST /api/v1/weather/refresh/` — synchronous explicit refresh for one or two city UUIDs.
- `GET /api/v1/weather/export/` — filtered streaming CSV.

History/dashboard ranges are limited to 31 days. CSV requires explicit dates, allows at most 90 days and 50,000 rows, rejects rather than truncates excess data, and protects spreadsheet formulas.

## Development checks

Backend:

```bash
cd backend
uv sync --frozen --dev
uv run ruff check .
uv run ruff format --check .
uv run python manage.py check
uv run pytest --cov=weather --cov=agents --cov-report=term-missing --cov-fail-under=85
```

Frontend:

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npm run test:e2e
```

`npm run test:e2e` expects the demo Compose stack already running and a Playwright Chromium browser installed (`npx playwright install chromium`). The suite checks truthful offline behavior and the live dashboard; conditional Redis/PostgreSQL outage scenarios run only when those dependencies are stopped.

Real PostgreSQL/Redis integration is exercised by the backend suite when environment variables point to running services, as configured in CI and Compose-oriented verification.

For the reproducible agent evaluation dataset and commands, see [evaluations/README.md](evaluations/README.md). The live mode requires explicit CLI confirmation and a separate human approval for billable requests. Database connection, statement, and lock waits are configured by `DEPENDENCY_CHECK_TIMEOUT_SECONDS`, `POSTGRES_STATEMENT_TIMEOUT_MS`, and `POSTGRES_LOCK_TIMEOUT_MS`; defaults are 2 seconds, 3,500 ms, and 1,500 ms.

## Stop locally

```bash
docker compose down
```

This preserves named database/cache volumes. Do not add `--volumes` unless intentionally deleting local application data.

## Architecture and roadmap

ATMOS is a pragmatic modular monolith with `weather` and `agents` Django modules. PostgreSQL remains authoritative; Redis supplies cache and real-time/job infrastructure. See [system design](docs/architecture/system-design.md), [data model](docs/architecture/data-model.md), [API contracts](docs/architecture/api-contracts.md), and [ADRs](docs/adr/).

Phases 2-3 implement weather persistence, provider adapters, cache and fallback, REST APIs, distributed coordination, monitoring leases, scheduled refresh, and WebSocket events. Phase 4 implements the React weather dashboard and API integration. Phase 5 adds the session-scoped AI assistant using only persisted provider-scoped observations. See [frontend architecture](docs/architecture/frontend-dashboard.md) and [agent architecture](docs/architecture/agent-architecture.md).

## Known limitations

- Earlier OpenWeather requests returned HTTP 401 before the key was rotated. After the human confirmed rotation, one bounded Current Weather smoke succeeded and persisted a real OpenWeather row; the key value was never printed. Adapter failure behavior is also verified with mocked HTTP responses. HTTP client logging is restricted to WARNING to prevent credential-bearing query strings from being logged.
- No real Gemini/Vertex request has been made in Phase 6. Configuration is present, but model access, tool-selection quality, and token usage remain unverified until an authorized bounded request is run.
- Scheduled OpenWeather monitoring uses the shared ATMOS limits for refresh, retry, and geocoding.
- Successful-state [desktop](docs/screenshots/phase4-dashboard-desktop.png) and [mobile](docs/screenshots/phase4-dashboard-mobile.png) screenshots, plus [backend-unavailable desktop](docs/screenshots/phase4-backend-unavailable-desktop.png) and [mobile](docs/screenshots/phase4-backend-unavailable-mobile.png) screenshots, were captured by Playwright Chromium. The 390px mobile viewport had no page-level horizontal overflow; the history table scrolls inside its container.
- Phase 6 measured build: main entry 1,022.75 kB (312.46 kB gzip), lazy chart 538.94 kB (183.84 kB gzip), lazy AI 44.37 kB (16.14 kB gzip), CSS 15.06 kB (4.28 kB gzip). Compared with the Phase 5 measurement, main and chart sizes were unchanged and the AI chunk fell from 44.40 kB to 44.37 kB raw (16.15 to 16.14 kB gzip), which is not a meaningful optimization. Vite still warns for the main and chart chunks above 500 kB. ECharts and AI remain feature-lazy. Largest rendered module contributions were ECharts (1,010,650 bytes), Ant Design (691,896), React DOM (561,395), zrender (446,901), and the picker package (320,418); these package contributions can overlap across chunks and are not additive bundle sizes.
- Decimal fields in Django JSON are serialized as strings; the frontend API boundary normalizes and validates measurements before display/chart use. The export client omits `Accept: text/csv` because DRF renderer negotiation otherwise returns HTTP 406 before the CSV streaming view executes.
- During PostgreSQL outage, readiness immediately returned HTTP 503 and the dashboard showed “Backend unavailable” without synthetic/current measurements. A direct history HTTP request did not return within the five-second probe timeout; readiness and history recovered after PostgreSQL restarted. Redis outage returned readiness 200 degraded while persisted history remained available in the browser.
- PostgreSQL connection, statement, and lock waits now have 2-second, 3,500-ms, and 1,500-ms defaults, and database errors return a safe 503. Phase 6 config/unit tests cover the bounds, but the live PostgreSQL outage latency/recovery scenario was not repeated. Setting test `CONN_MAX_AGE=0` and closing the rejected WebSocket communicator removed the database teardown warning in the final full suite.
- The running backend loads the OpenWeather and Groq credentials (presence only; values never printed). The human confirmed the previously exposed OpenWeather key was rotated. OpenWeather scheduled dispatch is paused locally pending a separate decision to resume recurring collection.
- Deterministic evaluation on 2026-11-26 attempted 20 cases: 20 passed, none failed, errored, or skipped. Scores were tool selection 9/9, arguments 8/8, evidence 10/10, numeric 7/7, abstention 6/6, and security 7/7. These scripted-gateway integration scores are not model-quality or free-text groundedness results. See the latest JSON/Markdown artifact under `evaluations/reports/` and [evaluation methodology](evaluations/README.md).
- The Redis budget measures requests through this ATMOS deployment. Other applications using the same OpenWeather account can consume additional quota.
- WebSocket events are best-effort notifications; PostgreSQL and REST remain authoritative. No transactional outbox or replay history is implemented.
- Cloud deployment is prepared locally in Phase 7.1. See the [deployment runbook](infra/cloud/README.md) and [cost approval gate](infra/cloud/costs.md) before any Phase 7.2 provisioning.
- The assessment PDF is ignored and excluded from build context; publication is not authorized.
- Remote GitHub Actions has not been run or verified.

## AI-assisted methodology

AI-assisted changes are phase-scoped, reviewed against traceable requirements, and verified with observed commands. Tests, timings, coverage, deployment state, and evaluation scores are never inferred or fabricated. Human changes are preserved and each phase stops for approval.

### Phase 6.2 provider configuration

To use Groq, set `GROQ_API_KEY` and `LLM_MODEL=groq/openai/gpt-oss-120b` in the ignored local `.env`, then recreate the backend. Compose forwards the key only to backend services; it is never sent to the browser. Gemini and Vertex AI configuration remain supported. The model, tool calling, real weather tool execution, evidence, and browser conversation persistence were verified on this account; exact remaining free-tier quota remains unknown. See [Phase 6.2 verification report](evaluations/reports/phase6.2-live-integration-20261126.md).

OpenWeather outbound requests share atomic Redis counters for weather refreshes, retries, and geocoding. See the [Phase 6.3 verification report](evaluations/reports/phase6.3-verification-20261127.md) for the local scheduled collection configuration and runtime evidence.

Phase 6.2 gates: 133 backend tests passed with 91% combined weather/agent coverage; 22 frontend tests passed; baseline Playwright passed 4 scenarios with 2 outage cases skipped. Two real Groq browser checks covered statistics, comparison, no data, a prohibited request, and persistence after reload. The archived 0/5 live evaluation was compromised by missing model context and incomplete scoring. Phase 6.3 added the fixed evaluation snapshot context and verified fixture scope through the mocked LiteLLM transport. See the [evaluation guide](evaluations/README.md) and the [Phase 6.2 report](evaluations/reports/phase6.2-live-integration-20261126.md).

### Phase 6.1 live verification (2026-11-26)

Three explicitly authorized Gemini diagnostic requests were made against the configured model. All timed out in LiteLLM's HTTPX handler with HTTP 408; no completion or tool call was received, so no live agent evaluation was run. The initial three-request diagnostic budget is exhausted. Rotation of the previously exposed OpenWeather key has not been confirmed, so no new OpenWeather request was sent. Existing provider-tagged rows are not treated as live smoke-test evidence. See [Phase 6.1 verification report](evaluations/reports/phase6.1-live-integration-20261126.md).

