# Requirements and Traceability

## Phase 2 implementation evidence (2026-11-25)

Phase 2 requirements map to the `weather` models/migrations, typed provider adapters, service/cache/repository modules, and `/api/v1/` tests. Phase 3 real-time requirements map to the Redis coordination/lease store, Celery tasks, post-commit publisher, Channels consumer, and integration tests. OpenWeather tests are mocked; no live provider request is claimed.

Phase 3 evidence (2026-11-25): 61 backend tests passed with 88.83% measured weather module coverage. Runtime checks observed a lease-triggered Celery dispatcher/worker refresh, an event delivered from the worker to a WebSocket connected to the ASGI backend, PostgreSQL 503 readiness and recovery, and Redis degraded readiness with database history preserved.

Phase 4 implementation (2026-11-26): the dashboard consumes versioned REST/WebSocket contracts through typed API clients and TanStack Query; responsive cards, ECharts series/comparison, backend history pagination/filtering, CSV download, selected-city lease renewal, refresh, and reconnect/reconciliation are implemented. Sixteen frontend unit/component tests and 61 backend regression tests passed; measured weather backend coverage was 89%. Playwright exercised the actual demo Compose stack, live charts/history/export/WebSocket reconnection, offline state, Redis degradation with usable history, and PostgreSQL outage without fabricated data. Desktop and mobile screenshots were captured. Phase 4 was subsequently approved. Remote CI remains unverified.

Phase 4.1 adds idempotent city catalog migration, city/time-dependent synthetic observations, opt-in bounded demo history generation, and explicit OpenWeather Geocoding candidate search/selection. REST history, dashboard series, CSV, cached observation lookup, and agent queries are provider-isolated. Local checks passed (81 backend tests, 18 frontend tests, static gates, Compose and HTTP proxy); measured weather coverage was 88.27%. The configured OpenWeather account returned HTTP 401 for two bounded city requests, so live-provider data rendering remains pending. Installed Chromium later passed applicable local dashboard/demo scenarios; dependency-outage scenarios were skipped while dependencies were healthy. See `docs/development-log.md`.

## Phase 5 traceability update

| Requirement | Implementation | Acceptance evidence |
|---|---|---|
| Persistent anonymous conversations/messages/runs/tool calls | `agents.models`, migration and session-scoped `agents.views` | UUID alone cannot authorize; HMAC session filter, CSRF, idempotency and overlap controls are tested |
| LiteLLM adapter, configurable model, no-credential behavior | `agents.llm`, settings and Compose configuration | Pinned 1.111.0; fake gateway only injected in tests; no paid provider call made |
| Typed read-only tool registry | `agents.schemas`, `agents.tools`, `agents.repository` | Three allowlisted tools, Pydantic argument validation, provider-scoped ORM queries and evidence |
| Bounded orchestration and grounded numeric answers | `agents.services` | Iteration/call/time/context limits and repeated-call detection; backend-derived numerical answer text |
| Integrated persisted chat and safe traces | Lazy frontend `features/agent` | TanStack Query history, safe text rendering and expandable sanitized tool evidence |
| Deterministic/live evaluation dataset and runner | `evaluations/phase5-agent-cases.json`, `evaluations/run_eval.py` | Versioned 20-case bilingual fixtures; deterministic fake mode in CI; live mode explicit opt-in and bounded |

Phase 5 local verification passed: 117 backend tests (88% weather coverage, 94% agent coverage), 21 frontend tests, static gates/build, three Chromium Playwright scenarios, and the rebuilt Compose stack with all six long-running services healthy and the agent migration applied. Two dependency-outage Playwright scenarios were skipped while PostgreSQL and Redis were healthy. No live Gemini/Vertex call was made; model provider activation remains pending. Exact evidence and limitations are in the Phase 5 final verification addendum in `docs/development-log.md`.

## Phase 6 traceability update

### Phase 6.1 live verification addendum (2026-11-26)

The user authorized up to three Gemini diagnostics and one OpenWeather smoke request. Three Gemini diagnostics were attempted and each resulted in a sanitized LiteLLM HTTPX timeout/HTTP 408; no live tool call or live agent evaluation succeeded. The OpenWeather request was withheld because rotation of the previously exposed key was not confirmed. Controlled PostgreSQL outage behavior was measured: liveness HTTP 200 (0.008420s), readiness HTTP 503 (3.964257s), valid history HTTP 503 with safe error (3.865989s), and readiness recovered to 200 after PostgreSQL restoration. Worker/Beat image recreation was withheld to avoid dispatching requests from 12 active OpenWeather leases. See `evaluations/reports/phase6.1-live-integration-20261126.md`; no live-model quality score is claimed.

Phase 6 local evidence (2026-11-26): deterministic runner attempted 20 isolated cases and passed 20/20; scored denominators were tool selection 9/9, argument accuracy 8/8, evidence validity 10/10, numeric accuracy 7/7, abstention/clarification 6/6, and security 7/7. This is deterministic fake-gateway integration, not live Gemini quality or full natural-language groundedness. Backend tests passed 123/123 with 90.54% combined weather/agent coverage; frontend Vitest passed 22/22. Selected Chromium scenarios (mocked tool trace and backend-unavailable UI) passed 2/2. Live provider requests and a PostgreSQL outage timing check remain pending. No remote CI run was observed.

| Requirement | Implementation | Acceptance evidence |
|---|---|---|
| Reproducible bilingual dataset | `evaluations/phase5-agent-cases.json` v2.0.0 | 20 cases; fixed reference time and deterministic fixture measurements; dedicated `evaluation` provenance |
| Deterministic evaluation execution | `evaluations/run_eval.py --mode deterministic` | Production service/registry/repository/persistence exercised with scripted gateway; CI gate; isolated rows/conversations cleaned by created IDs/run namespace |
| Optional live model evaluation | Same runner `--mode live --confirm-external-requests` | Sequential bounded request/case/tool budgets, retries disabled, deadline, no CI/live call by default |
| Objective reporting | JSON and Markdown output | Numerator/denominator metrics, per-case tool/argument/value/evidence/status checks, measured latency/tokens only |
| Security review | Agent and API tests plus manual boundary review | Fixed registry, Pydantic extra-forbid, session-HMAC isolation, CSRF, rate limits, safe errors/logging and no HTML execution |
| Database latency bound | PostgreSQL connect, statement and lock timeouts plus safe 503 mapping | Configurable limits and outage verification; no raw DB exception in REST responses |

Evaluation targets are targets, not presumed results. Deterministic tool selection checks confirm controlled plan execution and are not model-quality scores. Evidence validity checks database provenance/IDs, not complete natural-language groundedness.

## Source hierarchy and classification

The primary source is `Prueba Técnica Advanced Developer 1-2026112409532649 (1).pdf`, reviewed on 2026-11-24. `PDF-*` identifiers are assessment requirements. `PDF-BONUS-*` identifiers are explicitly optional assessment bonuses. `DEC-*` identifiers are project decisions from the approved project brief; they strengthen delivery but do not reclassify assessment items.

## Mandatory assessment requirements

| ID | Requirement | Phase | Acceptance evidence |
|---|---|---:|---|
| PDF-BE-01 | Django + DRF backend with PostgreSQL, mandatory Redis cache, Django Channels WebSockets | 1-3 | Services start; integration tests exercise actual PostgreSQL/Redis |
| PDF-BE-02 | `WeatherData`: id, city, temperature, humidity, wind speed, timestamp | 2 | Migration/model/constraints and model tests |
| PDF-BE-03 | Integrate OpenWeather or equivalent and handle failures/outages | 2-3 | Adapter contract tests and timeout/failure tests |
| PDF-BE-04 | Persist history and support efficient queries | 2 | Indexed schema and query tests |
| PDF-BE-05 | Cache recent data per city with documented TTL | 2-3 | Cache-aside implementation, TTL/config tests |
| PDF-API-01 | Paginated `GET /weather/`, city filtering, optimized dashboard endpoint, CSV export | 2 | Versioned equivalents, API tests, documented mapping |
| PDF-RT-01 | Emit events on inserts and provide frontend WebSocket channel | 3-4 | Commit-time event tests and E2E update flow |
| PDF-RES-01 | Database fallback on provider failure with clear logs | 3 | Failure integration tests and structured logs |
| PDF-SEC-01 | Validate inputs and basic SQL injection, XSS, CSRF protections where applicable | 2-6 | Security configuration/tests and review checklist |
| PDF-FE-01 | React + Vite and Ant Design or another UI library | 1,4 | Buildable TypeScript frontend using approved Ant Design |
| PDF-FE-02 | Select/compare two cities; temperature, humidity, wind cards | 4 | Responsive UI and E2E assertions |
| PDF-FE-03 | Historical/comparison charts and server-driven table pagination/city filter | 4 | ECharts views and E2E/API verification |
| PDF-FE-04 | WebSocket auto-update, CSV export, loading/error states, responsive design | 4 | Critical Playwright flows |
| PDF-INFRA-01 | Docker Compose: backend, frontend, Redis, PostgreSQL; one-command startup | 1,8 | Fresh `docker compose up` verification |
| PDF-DEL-01 | Public GitHub repository with code, Compose, seed or migrations, `.env.example`, README | 8 | Final repository inspection; publishing remains human-authorized |
| PDF-DEL-02 | README covers architecture, decisions/trade-offs, setup, variables, agent/tools, limits, actual time | 0,8 | README review; time only when supplied by human |
| PDF-DEL-03 | 10-15 minute demo video showing code/UI/agent/no-data case without secrets | 8 | Human-provided link and checklist |

## Optional assessment bonuses deliberately included

| ID | Bonus | Phase | Acceptance evidence |
|---|---|---:|---|
| PDF-BONUS-AI-01 | Chat agent grounded in persisted history | 5 | Grounded response and abstention tests |
| PDF-BONUS-AI-02 | At least two typed tools: `consultar_clima`, `calcular_estadistica` | 5 | Pydantic contracts/tool tests |
| PDF-BONUS-AI-03 | LiteLLM provider selection through `LLM_MODEL` | 5 | Configuration/adapter tests and docs |
| PDF-BONUS-AI-04 | Persist chat; expose sanitized tool activity; survive reload | 5 | Isolation/API/UI tests |
| PDF-BONUS-01 | Celery weather refresh jobs | 3 | Worker/Beat local flow and integration test |
| PDF-BONUS-02 | Robust WebSocket reconnection | 3-4 | Reconnect/resubscribe/resync E2E test |
| PDF-BONUS-03 | 5-10 case agent eval set and scoring script | 6 | Deterministic fixture and report with no invented score |
| PDF-BONUS-04 | Critical API/tool tests | 2-6 | CI test suites |
| PDF-BONUS-05 | Architecture diagram | 0 | Mermaid diagrams in system design |
| PDF-BONUS-06 | Public authenticated deployment | 7-8 | Optional deployed URL and access verification |
| PDF-BONUS-07 | Agent response streaming | Deferred | Only after mandatory and higher-value bonuses are complete |

## Approved project decisions and acceptance criteria

| ID | Decision | Phase | Acceptance criteria |
|---|---|---:|---|
| DEC-ARCH-01 | Modular monolith with hexagonal boundaries and `weather`/`agents` modules | 0-5 | Dependency direction matches system design; no premature microservices |
| DEC-DATA-01 | Canonical `City`; provider timestamp, UTC, normalized SI-like display units, idempotency | 2 | Constraints, documented unit conversions, duplicate/concurrency tests |
| DEC-CACHE-01 | Default TTL/refresh 300s, timeout 5s/attempt, two additional retries | 2-3 | Configurable settings and provider-limit review before implementation |
| DEC-API-01 | `/api/v1/`, default page 20/max 100, bounded series/exports | 2 | Contract tests and OpenAPI/manual contract alignment |
| DEC-LOCAL-01 | Compose additionally includes Celery worker and Beat, health checks, volumes, deterministic migrations | 1,3 | Clean-start test needs no undocumented command |
| DEC-DEMO-01 | Explicit deterministic demo mode without credentials; never silently synthetic | 1-2 | Visible source label and isolated fixtures/provider |
| DEC-AI-01 | Gemini proposed default, Vertex AI cloud config, max five tool iterations | 5 | Config and orchestration limit tests |
| DEC-SEC-01 | Anonymous session isolation locally; authenticated HTTP/WS publicly | 5,7 | Cross-session denial tests and cloud access verification |
| DEC-OBS-01 | Structured request/operation/cache/provider/fallback/agent/tool logs | 2-6 | Log-capture tests without secrets |
| DEC-QA-01 | pytest, Ruff, Vitest, ESLint, Playwright, GitHub Actions; 85% critical logic target | 1-6 | Reproducible CI and scoped coverage report |
| DEC-CLOUD-01 | Cloud Run/SQL/Memorystore/Scheduler/Groq/OpenWeather/Secrets/Artifact Registry/Logging | 7 | 7.1 gateway, refresh Job, weather snapshot, and guarded scripts prepared locally; cloud execution and cost approval pending |
| DEC-OPS-01 | 30-minute monitoring lease; renewal never calls provider; 31/90-day and 50,000-row limits | 1-3 | Configuration is validated; later behavior returns explicit limit errors |
| DEC-READY-01 | PostgreSQL gates readiness; Redis failure returns HTTP 200 degraded; provider/LLM excluded | 1 | Health endpoint and deterministic tests |
| DEC-FE-01 | Dark responsive design system; TanStack Query for REST; versioned native WebSocket with bounded reconnect and REST reconciliation | 4 | Typed feature API boundary; client unit tests; browser verification |
| DEC-FE-02 | Dashboard charts use bounded API series and gaps remain visible; labels use local timezone while requests use UTC | 4 | ECharts build and chart/browser checks; no synthetic browser points |
| DEC-CITY-01 | Add the approved 12 canonical demo cities without replacing existing identities or observations | 4.1 | Additive idempotent migration; preserve original Bogotá/London UUID and observation IDs |
| DEC-DEMO-02 | Generate reproducible, explicitly synthetic values and optional bounded historical demo observations | 4.1 | Deterministic provider tests; bounded 7-day command is idempotent and never overwrites rows |
| DEC-GEO-01 | Discover external cities only through fixed OpenWeather Geocoding, then persist only on explicit user selection | 4.1 | Bounded/cache/throttled candidate search, short-lived signed candidate, canonical deduplication and frontend test |
| DEC-PROV-01 | Never mix synthetic observations into real-provider current/history/dashboard/export or downstream agent evidence | 4.1-5 | Provider-scoped queries/fallback; regression tests; Phase 5 tools must filter configured provider |

## Cross-cutting acceptance criteria

### Phase 6.2 implementation addendum

| ID | Requirement | Owner | Verification |
| --- | --- | --- | --- |
| DEC-LLM-GROQ-01 | Configure Groq through LiteLLM model prefix and `GROQ_API_KEY` without changing agent orchestration; preserve Gemini and Vertex behavior | 6.2 | Gateway tests; authenticated model list; real completion/tool calls and persisted-data browser flow. Live evaluation runner still fails its intended quality cases |
| DEC-OW-BUDGET-01 | Atomically count OpenWeather current-weather calls, retries, and geocoding in shared Redis; fail closed when Redis coordination is unavailable | 6.2 | Unit/concurrent Redis tests and code path accounting; one bounded real Current Weather request persisted successfully |
| DEC-OW-PAUSE-01 | Allow scheduled refresh dispatch to remain safely paused during service recreation | 6.2 | Dispatch pause test; runtime `WEATHER_SCHEDULED_REFRESH_ENABLED=false`; one Beat and worker verified |

Phase 6.2 recorded 133 passing backend tests and 22 passing frontend tests. Live OpenWeather persistence and Groq tool calls were confirmed. The separate 0/5 diagnostic had incomplete model context and scoring. See the archived Phase 6.2 report for the original results and the Phase 6.3 correction.

| ID | Requirement | Owner | Verification |
| --- | --- | --- | --- |
| DEC-EVAL-SCOPE-01 | Pin the reference clock, scope tools to the run's canonical fixture catalog, and score persisted evidence | 6.3 | PostgreSQL regression through a mocked LiteLLM transport, 20/20 deterministic cases, and 20 live cases with 11 passing |
| DEC-LLM-DIAG-01 | Capture sanitized upstream request stage, allowlisted error codes, and quota headers | 6.3 | Adapter regression with an HTTP 400 and redaction checks. Quota headers recorded in live Groq runs |
| DEC-OW-PERM-01 | Optionally schedule up to 12 seeded cities, deduplicate them against leases, and apply the shared request budget | 6.3 | Dispatcher regression and authorized runtime verification through Beat, Worker, PostgreSQL, and WebSocket for six cities |

- Freshness and source are explicit in API/UI; stale fallback is never represented as fresh.
- Network calls occur outside database transactions. Persistence is idempotent; publication occurs only after commit.
- Cache or publication failure cannot roll back/corrupt committed observations.
- External API and LLM tests are deterministic in CI. No fabricated data, scores, hours, or results.
- Local behavior has no Google Cloud dependency.
- All requirements retain a phase owner; Phase 8 performs final traceability reconciliation.

## Explicit non-requirements/deferred scope

Microservices, Kubernetes, generic repositories, custom DI frameworks, LangChain, RAG/vector search, arbitrary SQL, a separate monitoring stack, Terraform before core completion, and agent streaming are not required. They are excluded unless later approved.

