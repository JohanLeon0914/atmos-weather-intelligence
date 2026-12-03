# ATMOS — Weather Intelligence Platform

ATMOS is a full-stack weather dashboard and evidence-grounded AI assistant built for a technical assessment. It combines persisted weather observations, historical comparison, real-time notifications, and bounded natural-language tools.

**Assessment deployment:** Retired after review on **December 2, 2026 (Colombia time)**. The former [Google Cloud URL](https://atmos7-web-5xm2gbi7sa-uc.a.run.app) is no longer active, and its evaluator credential was removed. See the [deployment and retirement record](infra/cloud/phase-7.2.md). Local Docker Compose remains the way to run ATMOS.

## Contents

- [What is implemented](#what-is-implemented)
- [Architecture](#architecture)
- [Run locally](#run-locally)
- [Providers and configuration](#providers-and-configuration)
- [API, persistence, and real time](#api-persistence-and-real-time)
- [ATMOS AI](#atmos-ai)
- [Verification and evaluation](#verification-and-evaluation)
- [Limitations](#limitations)
- [Development approach](#development-approach)
- [Deployment and retirement](#deployment-and-retirement)
- [Submission checklist](#submission-checklist)

## What is implemented

- A responsive React dashboard for two-city weather comparison, temperature/humidity/wind charts, filtered and paginated history, and bounded CSV export.
- A Django REST Framework weather service with OpenWeather and explicitly labelled deterministic demo adapters.
- PostgreSQL persistence, Redis cache and coordination, Django Channels over ASGI, and Celery Beat/Worker scheduling in local Compose.
- An isolated persistent AI conversation with typed, read-only database tools and structured evidence.
- A temporary, authenticated Google Cloud deployment for assessment. Its managed topology and cost decisions are documented separately.

## Architecture

ATMOS is a pragmatic modular monolith. The Django `weather` and `agents` modules share one backend and database while separating business responsibilities. Provider clients implement typed interfaces; application services orchestrate work and repositories contain weather-specific ORM queries.

![Local ATMOS architecture](docs/presentation/02-local-architecture.svg)

**Local responsibilities**

| Component | Responsibility |
| --- | --- |
| React, TypeScript, Vite, Ant Design | Dashboard and conversation UI |
| TanStack Query | Remote server state and query identity |
| Django REST Framework | Validated HTTP API and application services |
| Django Channels / ASGI | Best-effort weather notifications over WebSocket |
| PostgreSQL | Authoritative cities, immutable observations, agent runs and conversations |
| Redis | Weather cache, distributed coordination, Celery broker/result backend, and Channels layer |
| Celery Beat and Worker | Schedule refresh dispatch and perform asynchronous weather work |
| OpenWeather | Optional external weather and city-discovery provider |
| LiteLLM and Groq | Configurable model access and tool selection |

Beat schedules the dispatcher. Redis transports Celery messages; the dispatcher finds eligible leased cities and enqueues refresh tasks; workers execute the tasks. Redis coordinates and transports messages. It does not execute application logic.

The diagrams are editable in draw.io. Presentation exports and concise speaking cues are in [`docs/presentation/`](docs/presentation/).

## Run locally

Requirements: Docker Engine and Docker Compose v2.24 or newer. Host Python and Node are only needed to run checks outside containers.

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f frontend backend
```

Compose applies database migrations through a one-shot service. PostgreSQL and Redis use persistent named volumes. The local services are:

- Dashboard: <http://localhost:5173>
- Django API: <http://localhost:8000>
- Liveness: <http://localhost:8000/health/live/>
- Readiness: <http://localhost:8000/health/ready/>

To stop the services while keeping the database and Redis data:

```bash
docker compose down
```

Do not add `--volumes` unless you intentionally want to remove local application data. For a fresh clone, `.env` is optional. To use safe overrides, copy `.env.example` to `.env` (PowerShell: `Copy-Item .env.example .env`; macOS/Linux: `cp .env.example .env`). The example contains local-only defaults and blank external-provider credentials. Never commit `.env`.

Optional synthetic history can be generated explicitly, with clear `demo` provenance:

```bash
docker compose exec backend python manage.py generate_demo_history --days 7 --interval-minutes 60
```

This command writes synthetic observations into the local database; it is not needed for normal startup and must not be described as real provider data.

## Providers and configuration

`WEATHER_PROVIDER=demo` is the credential-free local default. It generates deterministic synthetic measurements with `demo` provenance and does not silently replace a failed real provider. The example LLM credential is blank, so ATMOS AI reports that it is unavailable until an authorized model credential is configured.

For live weather, set `WEATHER_PROVIDER=openweather` and `OPENWEATHER_API_KEY` in ignored local `.env`. For the assessment model, set `LLM_MODEL=groq/openai/gpt-oss-120b` and `GROQ_API_KEY`. The frontend receives neither key. Requests remain bounded by configured provider budgets, refresh intervals, timeouts, throttles, and agent limits. Do not activate a paid provider plan for this project.

`.env.example` documents Django security, PostgreSQL, Redis/Celery, Vite proxy, weather controls, history/export bounds, LLM limits, and logging. Production credentials are injected from Secret Manager. Gemini is the example default, while Groq is the verified assessment configuration. Vertex AI configuration is supported by the code, but the temporary cloud assessment deployment uses Groq.

## API, persistence, and real time

REST contracts are under `/api/v1/`. Important routes include:

- `GET /api/v1/cities/` and `POST /api/v1/cities/resolve/` — catalog search and explicit selection of a verified geocoding candidate.
- `GET /api/v1/dashboard-data/` — current readings and bounded series for two canonical cities.
- `GET /api/v1/weather/` — persisted, filtered, paginated observations.
- `POST /api/v1/weather/refresh/` — bounded explicit refresh.
- `GET /api/v1/weather/export/` — server-filtered CSV with row/range limits and formula-injection protection.

See [API contracts](docs/architecture/api-contracts.md) for full parameters, validation, limits, and error semantics.

PostgreSQL is the source of truth. Observation time and ingestion time are distinct; database uniqueness and idempotent inserts prevent duplicate observations. Redis cache-aside entries have a TTL, but freshness is determined from the observation timestamp. When Redis is unavailable, database-backed REST can degrade gracefully; PostgreSQL failure makes authoritative reads unavailable.

The `/ws/weather/` WebSocket sends post-commit notifications. Events can be delayed, duplicated, reordered, or missed and are not a durable event log. The client reconnects, resubscribes, and reconciles state through REST. Celery Beat and Worker are available locally; in the temporary cloud deployment, Cloud Scheduler invokes a bounded Cloud Run Job instead of keeping workers running continuously.

## ATMOS AI

The flow is: validate and persist the user message, orchestrate through LiteLLM, accept a model-selected tool only through the typed backend registry, validate arguments, run a read-only deterministic database operation, return evidence to the model, then persist the response and execution trace. The model never receives direct database or arbitrary command access.

Available tools:

- `consultar_clima` — retrieve persisted weather observations for a city and time range.
- `calcular_estadistica` — calculate supported statistics over persisted observations.
- `comparar_ciudades` — compare the same metric and interval across cities.

Pydantic schemas and backend checks validate tool arguments and results. Database calculations do not depend on the language model. Responses expose source, filters, counts, and observation evidence. The service asks for clarification when required inputs are missing and abstains when no matching data exists. These controls reduce unsupported answers; they do not guarantee that a probabilistic model will always choose or describe information correctly.

Conversations are isolated by an opaque anonymous session identifier and persisted in PostgreSQL. The agent is explicitly unavailable if its provider credential is not configured; no scripted model is substituted.

## Verification and evaluation

The figures below are the latest recorded phase evidence, not a fresh Phase 8.2 test run.

| Verification | Recorded result | Scope |
| --- | --- | --- |
| Backend tests | 140 passed | PostgreSQL/Redis regression suite at Phase 7.1; includes unit and integration coverage |
| Backend coverage | 90% combined for `weather` and `agents` | Measured report scope, not whole-repository coverage |
| Frontend unit/component tests | 22 passed | Vitest |
| Browser end-to-end checks | Dashboard, history/export, WebSocket recovery and agent scenarios were exercised; some dependency-outage cases were skipped when dependencies were healthy | Local Chromium/Compose evidence; see phase reports |
| Deterministic agent evaluation | 20/20 passed | Scripted fake gateway, isolated synthetic evaluation records and real backend tool/persistence contracts; not model-quality evidence |
| Live Groq evaluation | 11/20 passed; nine cases did not pass | Historical bounded run on the unchanged 20-case evaluation methodology; probabilistic provider behavior |
| Go gateway tests | Passed | Includes auth/header handling and the HTTP/1.1 WebSocket-upgrade proxy regression |
| Production smoke checks | Passed for the documented bounded scope | HTTPS/Basic Auth, IAM backend protection, health, historical data, charts, pagination, CSV, WSS, reconnect/REST reconciliation, scheduled job, and two bounded Groq tool turns |

The deterministic and live scores are intentionally reported separately. The live run exposed improvement areas in model tool arguments and temporal-range interpretation. Later backend handling for omitted city country and relative-hour ranges was addressed without changing the historical scores or evaluation method. Review the [evaluation guide](evaluations/README.md), [Phase 6.3 report](evaluations/reports/phase6.3-verification-20261127.md), [Phase 7.1 record](docs/development-log.md), and [Phase 7.2 deployment verification](infra/cloud/phase-7.2.md).

Useful local commands:

```bash
cd backend
uv sync --frozen --dev
uv run ruff check .
uv run ruff format --check .
uv run python manage.py check
uv run pytest --cov=weather --cov=agents --cov-report=term-missing --cov-fail-under=85
```

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npm run test:e2e
```

The browser tests need the local Compose stack and Playwright Chromium. Run the deterministic evaluation only against a migrated local Compose database:

```powershell
docker compose run --rm --no-deps --volume "${PWD}\evaluations:/evaluations" backend python /evaluations/run_eval.py --mode deterministic --output-dir /evaluations/reports
```

Live evaluation is opt-in, makes external model requests, and is not needed to reproduce deterministic checks. See [evaluation instructions](evaluations/README.md); do not run the live suite without separate authorization.

## Limitations

- The recorded live LLM score is 11/20. Tool choice and temporal interpretation can vary between model responses. Structured tool validation and deterministic calculations are backend controls; they do not make free-text model behavior infallible.
- The 20/20 deterministic score validates a controlled contract and isolated fixtures, not real-world forecast accuracy or language quality.
- WebSocket events are best-effort. REST and PostgreSQL remain authoritative after reconnect or a missed notification.
- Real weather refresh depends on OpenWeather availability and account quota. Demo rows are synthetic and explicitly labelled.
- Cloud Run can scale to zero and incur a cold start. Cloud SQL and Memorystore continue to incur idle charges while the temporary environment is available. The infrastructure is not zero-cost when idle.
- The single-zone shared-core database and Basic Redis configuration are assessment-sized and do not provide a production high-availability SLA. The service is temporary and protected by Basic Authentication, not a general user-account system.
- Actual development time was not tracked in the phase log, so no duration is claimed.
- GitHub Actions has not been independently verified on the remote repository.

## Development approach

Work followed assessment requirements in approved phases, with acceptance criteria, architecture decision records, incremental changes, automated checks, and human review. Codex assisted implementation and documentation; technical decisions, provider access, deployment, and verification remained subject to human authorization. See the [development log](docs/development-log.md), [requirements](docs/requirements.md), [implementation plan](docs/implementation-plan.md), and [architecture decision records](docs/adr/).

## Deployment and retirement

The temporary Google Cloud environment was retired on **December 2, 2026 (Colombia time)** after the assessment. The former URL is retained above for historical reference and no longer serves the application. During the assessment, Cloud Run could scale to zero and its first request could incur a cold start.

![Google Cloud architecture used for the retired assessment deployment](docs/presentation/06-google-cloud.svg)

Cloud Run, Cloud SQL, Memorystore, Scheduler, Cloud Run Jobs, Artifact Registry, Secret Manager versions, and ATMOS service accounts were removed after the local weather export was verified. Google Cloud is releasing a managed Direct VPC egress address before the dedicated ATMOS subnet can be deleted; this temporary network residue has no running compute. The project and its billing budget remain so delayed charges can be reviewed. See the [retirement record](infra/cloud/phase-7.2.md) and the [Cloud Run Direct VPC cleanup guidance](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc). The local Docker Compose data was preserved.

After the temporary deployment is retired, the local Docker Compose instructions above remain the supported way to run the project.

## Submission checklist

See the [final submission checklist](docs/submission-checklist.md) for repository publication scope, security review, placeholders, and approval-gated Git commands.

- [ ] Public GitHub repository: **add published repository URL**.
- [x] Recorded technical demonstration on YouTube: [ATMOS technical demonstration](https://www.youtube.com/watch?v=fvb8MoXJh_0). The video has already been recorded; a new recording is not required.
- [x] Assessment application verified during Phase 7.2 and retired after review on December 2, 2026.
- [x] Temporary evaluator credential removed from Secret Manager during retirement.
- [x] Retirement date and remaining managed network cleanup documented.
- [x] Local Compose startup and data-preserving stop instructions documented.
- [x] Known evaluation, provider, real-time, cold-start, and cost limitations documented.
- [x] Repository secret and history review completed for this submission; see final review notes supplied with the submission.

Repository publication, commit, and push require the project owner's explicit approval.
