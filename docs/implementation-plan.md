# Implementation Plan

## Planning assumptions

Five calendar days favor vertical completion and early integration. Estimates are engineering effort ranges, not claimed actual time. Phase gates remain mandatory even if the calendar requires rapid approval. Priorities: P0 assessment-critical; P1 high-value bonus/reliability; P2 optional polish.

Current execution status (2026-11-26): Phases 0-5 are approved. Phase 4.1 live weather activation remains pending. Phase 6 deterministic evaluation, local tests, and selected safe Chromium checks passed; external-provider smoke tests and a PostgreSQL outage timing run were not performed. The full frontend Playwright suite was not run because the configured real-provider environment makes its refresh/chat journeys external requests. Remote GitHub Actions has not been observed.

| Phase | Estimate | Priority | Dependencies | Deliverables and acceptance criteria |
|---|---:|---:|---|---|
| 0. Architecture & Planning | 4-6h | P0 | Assessment PDF | Required docs/ADRs/contracts/traceability complete; no app code; decisions/risks explicit |
| 1. Project Foundation | 5-7h | P0 | Phase 0 approval | Monorepo Django/Vite structure, locked uv/npm deps, config, Compose six services, health checks, deterministic migrations/startup, demo config, CI skeleton; clean `docker compose up` smoke |
| 2. Weather Data Engine | 7-10h | P0 | Foundation | City/WeatherData migrations, constraints/indexes, provider protocol/OpenWeather/demo adapters, query repository/services, cache-aside, history/dashboard/refresh/export APIs; unit/integration tests |
| 3. Real-Time & Resilience | 5-7h | P0/P1 | Engine | Channels groups/events/on-commit, timeout/retry/429/fallback, locks, structured logs, Celery worker/Beat monitored-city refresh; failure tests |
| 4. Frontend Dashboard | 8-11h | P0 | APIs/WS | Two-city responsive dashboard, cards/charts/history pagination/filter/export, freshness/source/connection status, query/WS reconnect handling, states/accessibility, component/E2E tests |
| 4.1 City Discovery & Provider Verification | 1-2h | P0/P1 | Phase 4 approved | Additive 12-city seed; deterministic bounded synthetic history; locally-first city discovery with explicit external-candidate persistence; provider provenance isolation; provider quota/terms review and mocked tests. Live provider calls remain conditional on credentials and approval. |
| 5. AI Agent & Tools | 7-10h | P1 bonus | Weather queries/UI shell | Conversation isolation/persistence, LiteLLM bounded orchestrator, typed tools/evidence/abstention, chat UI/tool status/history, deterministic tests |
| 6. Evaluation & Quality | 4-6h | P1 | Features | Versioned 20-case fixture/scorer, full quality gates, security/performance/query review, coverage report, critical Playwright flows, fixed defects |
| 7. Google Cloud Deployment | 5-8h | P2 bonus | Local completion and budget approval | Container publishing, Cloud Run/SQL/Memorystore/Scheduler or Job/Vertex/secrets/logging, auth, migrations, smoke/cost/teardown docs; optional Terraform only if time |
| 8. Final Delivery | 4-6h | P0 | All approved phases | Fresh-clone Compose proof, requirement reconciliation, README/runbook/limitations, public repo readiness, demo seed/migrations, video checklist/link supplied by human, final report |

Total full planned effort is approximately 49-71 hours, which is aggressive. Approval latency and external account setup are not included.

## Phase details

### Phase 1 acceptance

- Repository matches planned top-level layout without unnecessary nesting.
- Lockfiles and version constraints are reproducible; `.env.example` contains names/safe defaults only.
- Compose includes backend, frontend, PostgreSQL, Redis, worker, Beat; health checks/volumes/start order are deterministic.
- Backend/frontend minimal health/build smoke works; no business feature is claimed.
- Demo mode/config is explicit; security defaults are not globally disabled.

### Phase 2 acceptance

- Migrations enforce canonical city/weather rules and concurrent idempotency.
- Provider normalization and current/history/dashboard/export use cases satisfy contracts.
- Redis latest cache has documented key/TTL/failure behavior.
- Tests prove filtering, pagination, N+1 budget, CSV safety, cache paths, duplicates.

### Phase 3 acceptance

- Events occur only for committed new rows and conform to schema.
- Provider timeouts/retries/429/fallback and Redis/publisher failures behave as designed.
- Monitoring is leased/bounded and Celery entry points reuse services.
- Structured logs and health semantics are verified without secrets.

Phase 3 status (2026-11-25): implementation and local backend/runtime verification complete. CI coverage is 88.83% for `weather`; all 61 backend tests pass. Cross-process WebSocket delivery, broker-to-worker refresh, and database/Redis degraded behavior were observed. Remote GitHub Actions was not run.

### Phase 4 acceptance

- Mandatory evaluator dashboard flows are responsive and accessible with transparent freshness/source.
- Backend-driven paging/filtering/export and comparison charts work.
- WebSocket reconnect/resubscribe/REST-resync is bounded and tested.

Phase 4 verification note (2026-11-26): 17 frontend unit/component tests passed; backend regression suite passed 61 tests with 89% measured `weather` coverage. Ruff, formatting, Django checks, TypeScript, ESLint, frontend production build and Compose configuration passed. Actual Chromium/Compose checks passed for live dashboard data/charts/history/page-size and city filters/CSV/WebSocket reconnect/mobile overflow; Redis-down mode kept REST history usable and readiness degraded; PostgreSQL-down mode surfaced unavailability without fabricated readings. Both dependencies recovered without data loss; all six long-running services were healthy afterward and migration exited 0. Production output measured 1,018.54 kB main JS (311.05 kB gzip), 538.94 kB lazy chart (183.83 kB gzip), and 13.40 kB CSS (3.91 kB gzip). Remote CI remains unverified.

### Phase 4.1 acceptance

- The catalog migration is additive/idempotent, includes the approved 12 cities, and preserves existing IDs and observations.
- Demo measurements vary reproducibly by canonical city and observation time; optional history generation is bounded to seven days and does not overwrite rows.
- Demo and real-provider observations remain isolated in fallback, history, dashboard, CSV, and future agent evidence.
- Local city search works in demo mode. OpenWeather Geocoding is fixed-endpoint, cached, throttled, bounded, and returns candidates without persistence until signed-candidate selection.
- Backend/frontend regression, lint, typecheck, production build, and local Compose checks pass. If credentials and explicit authorization are present, bound the live provider smoke to two cities; otherwise report it pending. A provider HTTP 401 also leaves live-provider verification pending.

Phase 4.1 verification note (2026-11-26): 81 backend tests passed against PostgreSQL/Redis with 88.27% measured `weather` coverage; 18 frontend tests, Ruff lint/format, ESLint, TypeScript, build, Django checks, migration check, Compose config/build, all six service health checks, and same-origin frontend proxy HTTP checks passed. OpenWeather returned HTTP 401 to both bounded real smoke requests; no measurements were stored. The configured key should be rotated before reuse because the first HTTP client log included its query string; logging was corrected and regression checked. Installed Chromium subsequently passed the applicable local demo/dashboard Playwright scenarios; dependency outage scenarios were skipped while dependencies were healthy. Live-provider activation remains pending.

Phase 4.1 final verification addendum (2026-11-26): The locally configured key was confirmed present and matching in backend, Celery worker, and Beat containers without printing its value. A single bounded refresh attempt through the local PowerShell HTTP client ended in a client-side `NullReferenceException`, so it yielded no reliable provider HTTP status and was not repeated. The runtime was explicitly returned to `WEATHER_PROVIDER=demo`; bounded history generation created 2,024 rows across 12 cities without replacing existing data, and the rolling seven-day window subsequently contained 2,052 demo observations. Installed Chromium ran the Playwright suite: two applicable scenarios passed; two dependency-outage scenarios were skipped because those dependencies were healthy. The E2E expected city pair was aligned to the new catalog defaults. Permanent monitored-city configuration and a provider-wide request budget shared across refresh, retries, and geocoding remain unimplemented; the 600-second per-city OpenWeather floor is in place. Compose services were healthy; Phase 5 was subsequently approved.

### Phase 5 acceptance

- Session-scoped conversations survive reload and reject cross-session access.
- Fixed typed tools query only persisted weather data and return evidence.
- Agent clarifies/abstains/fails safely within iteration/time/token bounds; provider is config-only.

Phase 5 verification update (2026-11-26): LiteLLM adapter/factory, session-HMAC conversation and message/run/tool persistence, three Pydantic argument/result-validated read-only tools, provider-scoped ORM queries/aggregates, bounded orchestration, deterministic server-rendered numeric responses, lazy React chat, and initial ten-case fixtures are implemented. Final verification passed: 117 backend tests (weather coverage 88%, agent coverage 94%, 91% combined), 21 frontend tests, Ruff/Django checks, frontend lint/typecheck/build, and Chromium Playwright (3 passed, 2 outage scenarios skipped while dependencies were healthy). Compose services and migrations were healthy; actual LLM provider verification is pending and no paid request was made. See the final Phase 5 addendum in `docs/development-log.md` for exact outcomes.

### Phase 6 acceptance

- Versioned bilingual cases exercise the production agent service against per-run isolated evaluation-provider observations; exact run-created fixture IDs are cleaned up.
- Deterministic fake mode reports orchestration/tool contract results separately from live model selection quality; live mode requires explicit opt-in, case/request/tool budgets and deadline.
- JSON and Markdown reports expose metric numerator/denominator, per-case failure, evidence/provenance, measured latency, token usage only when actually returned, and limitations.
- Full backend/frontend quality gates, Playwright critical paths, dependency review, security review and DB outage recovery are performed; 85% coverage is measured, not estimated.
- No live OpenWeather or Gemini requests occur without explicit human authorization; no billing/subscription change or cloud provisioning.

### Phase 7 acceptance

- Phase 7.1 prepares and tests the production gateway, weather-only migration, Job command, and approval-guarded scripts. The estimate, operating envelope, full teardown sequence, and exact cloud smoke tests are in the [cloud runbook](../infra/cloud/README.md).
- Phase 7.2 requires explicit authorization after the [cost review](../infra/cloud/costs.md). Verify IAM enforcement, private Redis TLS, Cloud SQL import, authenticated scheduling, end-to-end application behavior, and billing.
- Local Compose remains fully functional. A verified cutover disables local provider traffic only when cloud collection takes over.

### Phase 8 acceptance

- Fresh-clone evaluator path needs only documented commands/config.
- Mandatory traceability has evidence, planned-vs-implemented status is accurate, no secrets/generated junk are committed.
- README includes actual time only if provided. Human records and supplies the 10-15 minute video link.

## Dependency chain

`0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 8`; Phase 7 begins only after local completeness and can be omitted. Frontend shell work may overlap late Phase 2 after approval, but completion gates remain ordered.

## Risk register

| Risk | Likelihood / impact | Mitigation | Trigger/owner decision |
|---|---|---|---|
| Five-day over-scope | High / High | P0 vertical slice first; reduction ladder below | Daily gate review |
| Provider quota/key/terms | Medium / High | configurable adapter, locks, explicit demo mode, fixtures | Verify before Phase 2 |
| WebSocket/Redis integration | Medium / High | early on-commit contract and real Redis integration tests | Phase 3 |
| Concurrent duplicate ingestion | Medium / High | DB uniqueness + conflict-safe insert tests | Phase 2 |
| Compose startup races/migrations | Medium / High | health checks and one migration owner | Phase 1 |
| LLM nondeterminism/cost | High / Medium | deterministic mocked CI, strict budgets, optional live eval | Phase 5-6 |
| Anonymous data leakage | Medium / High | opaque token digest and ownership filters/tests | Phase 5 |
| Cloud IAM/VPC/SQL limits/cost | Medium / High | optional approval gate, least privilege, concurrency caps, teardown | Before Phase 7 |
| Browser compatibility/chart load | Low / Medium | point bounds, responsive/E2E tests | Phase 4 |
| PDF path/source ambiguity | Low / Medium | primary source recorded; decisions separately identified | Phase 0 complete |

## Scope reduction ladder

If schedule compresses, preserve every Part A requirement and runnable Compose first:

1. Drop Terraform and cloud deployment (retain design docs).
2. Drop agent streaming, advanced styling, optional third comparison tool, and live LLM eval.
3. Simplify Celery monitoring UX while keeping worker/Beat services and reusable scheduled refresh.
4. Reduce agent UI polish/eval count to assessment minimum five, while retaining two typed tools, grounding, abstention, evidence, and tests.
5. Reduce chart variants but retain required historical and two-city comparison charts.

Never cut input validation, truthful freshness/source, DB fallback, mandatory Redis cache, history/pagination/export, WebSocket updates, Compose reproducibility, or secret protection. If the AI bonus threatens mandatory completeness, defer Phase 5 and report it clearly.

## Decisions resolved for Phase 1

- Monitoring lease: configurable 30 minutes; dashboard renewal does not trigger provider access.
- Limits: configurable 31-day history/dashboard range, 90-day export range, and 50,000 export rows; violations are explicit validation errors, never silent truncation.
- Readiness: PostgreSQL failure returns 503; Redis failure with working PostgreSQL returns 200 degraded; weather/LLM availability is excluded.
- Provider: OpenWeather remains proposed; quota/terms review occurs before Phase 2 and no Phase 1 live calls occur.
- Cloud: architecture remains approved, while provisioning and budget approval are deferred to Phase 7.

