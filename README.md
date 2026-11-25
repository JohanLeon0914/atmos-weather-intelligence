# ATMOS - Weather Intelligence Platform

ATMOS is a real-time weather analytics and grounded AI assistant technical assessment. The repository currently implements the Phase 1 application foundation: a Django ASGI backend, dependency-aware health API, React application shell, Redis/PostgreSQL configuration, Celery processes, Docker Compose topology, tests, and CI configuration.

> Status: Phase 1 foundation implemented but runtime verification is pending where local tools are unavailable. Weather observations, provider calls, charts, history/export, WebSocket subscriptions, and the AI agent are not implemented.

## Implemented functionality

- Django 5.2/DRF ASGI project configured for PostgreSQL, Redis cache, Channels, and Celery.
- `GET /health/live/` process liveness endpoint.
- `GET /health/ready/` with healthy, Redis-degraded, and PostgreSQL-unavailable semantics.
- React/Vite/TypeScript/Ant Design shell using TanStack Query to display actual backend connectivity.
- Six long-running Compose services: frontend, backend, PostgreSQL, Redis, Celery worker, and Celery Beat, plus a one-shot migration service.
- Reproducible Python/npm manifests, foundation tests, lint/type/build scripts, and GitHub Actions CI.
- Explicit credential-free configuration. Demo mode currently provides configuration only and never fabricates weather data.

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

Browser API requests use relative same-origin paths. During development, Vite proxies `/health` to `VITE_PROXY_TARGET`; inside Compose that target is `http://backend:8000`, while the browser only accesses `localhost:5173`.

## Health behavior

| PostgreSQL | Redis | HTTP | Status | Operational meaning |
|---|---|---:|---|---|
| Available | Available | 200 | `healthy` | Foundation dependencies available |
| Available | Unavailable | 200 | `degraded` | Database REST remains possible; cache, cross-instance WebSockets, Redis-broker jobs, locks, and monitoring leases are limited |
| Unavailable | Any | 503 | `unavailable` | Authoritative data operations cannot run |

Liveness never checks external services. Readiness never checks OpenWeather or an LLM and returns no connection strings, credentials, or raw exceptions.

## Environment configuration

[`.env.example`](.env.example) documents Django/security, PostgreSQL, Redis/Celery, frontend ports/proxy, weather/provider controls, approved TTL/range/lease limits, planned LLM bounds, and logging. Local defaults are intentionally non-secret. `ATMOS_ENV=production` requires an injected `DJANGO_SECRET_KEY`; real provider/LLM credentials must use secret injection and must never be committed.

`WEATHER_PROVIDER=demo` and `LLM_MODEL=demo` explicitly permit credential-free startup. Their deterministic business behavior belongs to later phases; Phase 1 does not silently create synthetic measurements or agent answers.

## Development checks

Backend:

```bash
cd backend
uv sync --frozen --dev
uv run ruff check .
uv run ruff format --check .
uv run python manage.py check
uv run pytest
```

Frontend:

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

Real PostgreSQL/Redis integration is exercised by the backend suite when environment variables point to running services, as configured in CI and Compose-oriented verification.

## Stop locally

```bash
docker compose down
```

This preserves named database/cache volumes. Do not add `--volumes` unless intentionally deleting local application data.

## Architecture and roadmap

ATMOS is a pragmatic modular monolith with `weather` and `agents` Django modules. PostgreSQL remains authoritative; Redis supplies cache and real-time/job infrastructure. See [system design](docs/architecture/system-design.md), [data model](docs/architecture/data-model.md), [API contracts](docs/architecture/api-contracts.md), and [ADRs](docs/adr/).

Phase 2 will implement canonical city and weather models, provider/demo adapters, persistence, cache-aside behavior, and weather REST endpoints only after approval. Subsequent phases add resilience/real-time behavior, dashboard features, grounded agent tools, evaluation, optional cloud deployment, and final delivery.

## Known limitations

- No weather business model, provider integration, observations, cache workflow, charts, history, export, WebSocket weather route, or agent exists yet.
- Celery worker and Beat intentionally have no weather tasks.
- Cloud infrastructure and Terraform are absent by design.
- The assessment PDF is ignored and excluded from build context; publication is not authorized.
- Local verification depends on installed Docker/uv and package access; consult the current development log for the latest observed results.

## AI-assisted methodology

AI-assisted changes are phase-scoped, reviewed against traceable requirements, and verified with observed commands. Tests, timings, coverage, deployment state, and evaluation scores are never inferred or fabricated. Human changes are preserved and each phase stops for approval.

