# Requirements and Traceability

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
| DEC-CLOUD-01 | Cloud Run/SQL/Memorystore/Scheduler/Vertex/Secrets/Artifact Registry/Logging | 7 | Design validated; provisioning requires separate approval |
| DEC-OPS-01 | 30-minute monitoring lease; renewal never calls provider; 31/90-day and 50,000-row limits | 1-3 | Configuration is validated; later behavior returns explicit limit errors |
| DEC-READY-01 | PostgreSQL gates readiness; Redis failure returns HTTP 200 degraded; provider/LLM excluded | 1 | Health endpoint and deterministic tests |

## Cross-cutting acceptance criteria

- Freshness and source are explicit in API/UI; stale fallback is never represented as fresh.
- Network calls occur outside database transactions. Persistence is idempotent; publication occurs only after commit.
- Cache or publication failure cannot roll back/corrupt committed observations.
- External API and LLM tests are deterministic in CI. No fabricated data, scores, hours, or results.
- Local behavior has no Google Cloud dependency.
- All requirements retain a phase owner; Phase 8 performs final traceability reconciliation.

## Explicit non-requirements/deferred scope

Microservices, Kubernetes, generic repositories, custom DI frameworks, LangChain, RAG/vector search, arbitrary SQL, a separate monitoring stack, Terraform before core completion, and agent streaming are not required. They are excluded unless later approved.

