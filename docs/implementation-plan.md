# Implementation Plan

## Planning assumptions

Five calendar days favor vertical completion and early integration. Estimates are engineering effort ranges, not claimed actual time. Phase gates remain mandatory even if the calendar requires rapid approval. Priorities: P0 assessment-critical; P1 high-value bonus/reliability; P2 optional polish.

Current execution status: Phase 0 is approved. Phase 1 source and configuration are implemented, but Phase 1 remains incomplete until `uv.lock` is generated and the mandatory backend, frontend, and Docker verification completes in an environment with uv, Docker, and package-registry access.

| Phase | Estimate | Priority | Dependencies | Deliverables and acceptance criteria |
|---|---:|---:|---|---|
| 0. Architecture & Planning | 4-6h | P0 | Assessment PDF | Required docs/ADRs/contracts/traceability complete; no app code; decisions/risks explicit |
| 1. Project Foundation | 5-7h | P0 | Phase 0 approval | Monorepo Django/Vite structure, locked uv/npm deps, config, Compose six services, health checks, deterministic migrations/startup, demo config, CI skeleton; clean `docker compose up` smoke |
| 2. Weather Data Engine | 7-10h | P0 | Foundation | City/WeatherData migrations, constraints/indexes, provider protocol/OpenWeather/demo adapters, query repository/services, cache-aside, history/dashboard/refresh/export APIs; unit/integration tests |
| 3. Real-Time & Resilience | 5-7h | P0/P1 | Engine | Channels groups/events/on-commit, timeout/retry/429/fallback, locks, structured logs, Celery worker/Beat monitored-city refresh; failure tests |
| 4. Frontend Dashboard | 8-11h | P0 | APIs/WS | Two-city responsive dashboard, cards/charts/history pagination/filter/export, freshness/source/connection status, query/WS reconnect handling, states/accessibility, component/E2E tests |
| 5. AI Agent & Tools | 7-10h | P1 bonus | Weather queries/UI shell | Conversation isolation/persistence, LiteLLM bounded orchestrator, typed tools/evidence/abstention, chat UI/tool status/history, deterministic tests |
| 6. Evaluation & Quality | 4-6h | P1 | Features | Ten-case eval fixture/scorer, full quality gates, security/performance/query review, coverage report, critical Playwright flows, fixed defects |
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

### Phase 4 acceptance

- Mandatory evaluator dashboard flows are responsive and accessible with transparent freshness/source.
- Backend-driven paging/filtering/export and comparison charts work.
- WebSocket reconnect/resubscribe/REST-resync is bounded and tested.

### Phase 5 acceptance

- Session-scoped conversations survive reload and reject cross-session access.
- Fixed typed tools query only persisted weather data and return evidence.
- Agent clarifies/abstains/fails safely within iteration/time/token bounds; provider is config-only.

### Phase 6 acceptance

- Deterministic eval cases/scorer are reproducible and tool correctness is separately reported.
- Critical quality gates pass or exceptions are documented; 85% critical-logic target measured honestly.

### Phase 7 acceptance

- Only after explicit authorization/budget: authenticated HTTP/WSS deployment, private Redis, least-privilege service accounts, migration and scheduler authentication, smoke proof, cost/teardown guide.
- Local Compose remains fully functional and business logic unchanged.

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

