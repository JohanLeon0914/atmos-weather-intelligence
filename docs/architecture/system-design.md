# System Design

## Context and goals

ATMOS serves an evaluator using a browser. It obtains current observations from a configured weather provider, retains immutable history, presents REST and real-time analytics, and optionally lets a grounded AI assistant query only persisted data. PostgreSQL is the source of truth. Redis is a mandatory performance and messaging dependency but its temporary failure must not corrupt data. External weather and LLM providers are not readiness-critical.

```mermaid
flowchart LR
    User[Evaluator] -->|HTTPS / WSS| UI[React dashboard and chat]
    UI -->|REST| API[Django ASGI application]
    UI <-->|weather events| API
    API --> DB[(PostgreSQL)]
    API --> Redis[(Redis cache and channel layer)]
    API --> WeatherAPI[Weather provider]
    API --> LLM[LLM via LiteLLM]
```

## Component responsibilities and dependency direction

- **Frontend**: feature-based dashboard, history, assistant, shared API client/UI, and one bounded WebSocket manager. TanStack Query owns server state; only local UI state is component/context state.
- **DRF/Channels/Celery adapters**: validate transport concerns, establish identity/context, invoke use cases, and map results/errors. They contain no duplicated business workflow.
- **Weather application services**: resolve cities, retrieve/refresh observations, enforce freshness/fallback, query bounded history/dashboard/export data, and coordinate persistence/cache/events.
- **Weather domain/ports**: typed observations, freshness/source semantics, provider/cache/repository/publisher interfaces.
- **Agents application services**: conversations, bounded orchestration, tool registry, evidence assembly, safe errors.
- **Infrastructure adapters**: Django ORM repositories, Redis cache, OpenWeather HTTP adapter, Channels publisher, LiteLLM client.

Dependency direction is `delivery/infrastructure -> application -> domain/ports`; the domain never imports DRF, Channels, Celery, Redis, OpenWeather, or LiteLLM. Django models remain practical persistence models; repositories encapsulate only non-trivial history/aggregation/locking queries.

```mermaid
flowchart TB
    Entry[DRF views / Channels consumers / Celery tasks] --> Services[Application services]
    Services --> Domain[Domain types and policies]
    Services --> Ports[Typed ports]
    Adapters[Django ORM / Redis / OpenWeather / Channels / LiteLLM] -. implement .-> Ports
    Agents[Agent tools] --> WeatherQueries[Weather query service]
```

## Proposed repository organization

```text
backend/                 Django project, weather and agents modules
frontend/                Vite/React feature-based application
infra/                   Optional cloud assets; no local business logic
docs/
  adr/
  architecture/
evaluations/             Versioned deterministic agent cases/results schema
.github/workflows/       Reproducible CI
docker-compose.yml       Complete local topology
.env.example             Safe configuration names/defaults
AGENTS.md
README.md
```

Backend packages will follow Django conventions without redundant `src/project/backend` nesting. Frontend features are `weather-dashboard`, `historical-analytics`, and `ai-assistant`, with shared API/UI/WebSocket modules. `uv.lock` and `package-lock.json` are created in Phase 1.

## Local topology

Docker Compose will define frontend, backend ASGI, PostgreSQL, Redis, Celery worker, and Celery Beat. A short-lived migration step (or idempotent backend entrypoint guarded by an explicit migration command) completes before serving; services use health checks and dependency conditions. PostgreSQL/Redis use named volumes. The browser reaches only frontend/backend ports. Demo mode is explicit and labeled; deterministic fixtures are never mixed with real observations.

```mermaid
flowchart LR
    Browser --> Frontend[frontend: Vite/Nginx]
    Browser --> Backend[backend: ASGI]
    Backend --> PG[(postgres volume)]
    Backend --> R[(redis volume)]
    Worker[celery worker] --> PG
    Worker --> R
    Beat[celery beat] --> R
    Backend --> Provider[External weather/LLM optional]
```

## Cloud topology

The prepared Phase 7.1 design uses separate Cloud Run services for the static React gateway and Django ASGI. The gateway protects HTTP and WSS with Basic auth and forwards requests to the IAM-restricted Django service. WebSocket connections time out and clients reconnect, resubscribe and reconcile from REST. Cloud SQL stores observations and conversations. Private Memorystore supplies Redis cache, channel distribution and provider accounting. Cloud Scheduler starts a bounded Job using OAuth. Both the scheduler and the API reuse the existing ingestion service. A separate one-off Job owns schema migrations. The [runbook](../../infra/cloud/README.md) documents credentials, network settings, data transfer and the cost gate.

```mermaid
flowchart TB
    User -->|Basic auth over HTTPS and WSS| FE[Cloud Run React gateway]
    FE -->|Audience-bound Google ID token| BE[Cloud Run Django ASGI]
    BE --> SQL[(Cloud SQL PostgreSQL)]
    BE --> MEM[(Memorystore Redis)]
    BE --> Groq[Groq via LiteLLM]
    BE --> Wx[Weather provider]
    Scheduler[Cloud Scheduler] -->|OAuth| Refresh[Cloud Run refresh Job]
    Refresh --> SQL
    Refresh --> MEM
    Secrets[Secret Manager] -. inject .-> BE
    Registry[Artifact Registry] -. images .-> FE
    Registry -. images .-> BE
    BE --> Logs[Cloud Logging]
```

## Weather ingestion sequence

Fresh means `now - observation.timestamp <= WEATHER_CACHE_TTL_SECONDS` and cache metadata is valid. A cached observation can be returned immediately. A database observation is returned as fresh only if it meets the same policy; otherwise a provider request is attempted. Source (`provider`, `cache`, `database_fallback`, or `demo`) and `is_stale` are always returned.

```mermaid
sequenceDiagram
    participant C as Caller
    participant S as Weather service
    participant R as Redis
    participant D as PostgreSQL
    participant P as Provider
    participant W as WS publisher
    C->>S: get_or_refresh(city)
    S->>R: get weather:latest:v1:{city_id}
    alt fresh cache hit
        R-->>S: observation + freshness metadata
        S-->>C: data(source=cache, stale=false)
    else miss/unavailable/stale
        S->>D: latest observation
        alt database observation fresh
            D-->>S: observation
        else refresh needed
            S->>R: acquire short refresh lock (best effort)
            S->>P: request outside transaction (5s, bounded retry)
            alt provider success
                P-->>S: normalized observation
                S->>D: atomic idempotent insert
                D-->>S: persisted row (new or existing)
                S->>R: update cache (best effort)
                S-->>W: publish after commit (new row only)
            else provider failure
                S->>D: latest observation
                D-->>S: stale fallback or none
            end
        end
        S-->>C: explicit source/freshness or controlled no-data error
    end
```

Retries: at most two additional attempts, exponential backoff with jitter, only for configured transient failures. For HTTP 429, honor bounded `Retry-After`; if it exceeds request budget, fall back immediately. A distributed lock reduces stampedes; lock losers briefly re-read cache/DB and do not wait unboundedly. Unique constraints make races safe. Network calls never occur inside DB transactions. Cache write/event failure is logged but cannot undo persistence.

### Monitoring boundedness

A city becomes monitored on explicit monitor/refresh or WebSocket subscription. Redis stores a sorted-set lease scored by expiry; the default is 30 minutes. Lua activation removes expired entries, enforces the configured global cap, and renews an existing member without changing its count. Enumeration uses bounded score queries, never key scans. Renewal never calls the provider. Beat dispatches only active cities in bounded batches. On Redis failure, scheduled refresh and lease activation pause safely.

Refresh locks use `weather:refresh-lock:v1:{provider}:{city_uuid}`, random owner tokens, atomic `SET NX EX`, and compare-token/delete Lua release. Locks expire after a bounded duration. Contenders poll persisted state for at most the configured short wait, then return fallback or a controlled error. After lock acquisition, the service checks again for a newly fresh row. Real provider traffic fails closed when coordination is unavailable; Demo remains available. PostgreSQL uniqueness is the final duplicate defense.

## WebSocket update sequence and consistency

```mermaid
sequenceDiagram
    participant S as Ingestion service
    participant D as PostgreSQL
    participant CH as Channels/Redis
    participant UI as Frontend
    S->>D: insert observation in transaction
    D-->>S: commit
    S->>CH: transaction.on_commit publish city group
    CH-->>UI: weather.observation.created.v1
    UI->>UI: dedupe event_id/observation_id; reject older state
    UI->>UI: invalidate bounded TanStack queries
    Note over UI,CH: On reconnect: resubscribe then REST resync
```

Delivery is best-effort and may duplicate, reorder, or be missed. PostgreSQL and REST are authoritative. Clients subscribe to at most two selected city IDs, use exponential backoff with jitter and a capped delay, stop/reduce retry while offline/hidden, resubscribe, and refetch REST latest/history after reconnect. Acknowledgements do not imply replay. Events contain no claim of durable exactly-once delivery.

The repository registers Channels publication with `transaction.on_commit`, only for a newly created row. Publication failure is logged and cannot undo a commit. A process can stop after commit and before publishing, so a notification can be lost; a transactional outbox was not added because REST reconciliation satisfies the current delivery contract without a durable replay requirement. Celery retries are not layered over provider retries: workers report controlled refresh failures, while transient retries remain bounded inside the provider adapter.

## Agent tool execution sequence

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent service
    participant L as LiteLLM
    participant T as Typed registry
    participant Q as Weather query service
    participant D as PostgreSQL
    U->>A: message (session-scoped conversation)
    A->>L: prompt + fixed tool schemas
    L-->>A: tool request
    A->>T: validate allowlisted name and Pydantic args
    T->>Q: bounded query/aggregate
    Q->>D: ORM query
    D-->>Q: rows/aggregate + evidence
    Q-->>T: sanitized structured result
    T-->>A: result + duration/status
    A->>L: tool result as untrusted data
    L-->>A: response plan
    A-->>U: grounded answer or clarification/abstention
```

At most five iterations, a total timeout, token budget, date/range/row limits, and fixed registry apply. Backend values are rendered from tool output where feasible; the LLM does not perform authoritative arithmetic. Missing data differs from tool/system failure. Prompts and results are untrusted. No hidden reasoning is stored.

## Failure modes and responses

| Failure | Behavior | Readiness impact |
|---|---|---|
| Weather provider timeout/5xx/429 | bounded retry; honor bounded Retry-After; stale DB fallback; explicit source | No |
| No provider and no persisted row | typed `weather_data_unavailable`, not synthetic data | No |
| Redis unavailable | historical reads remain available; cache, real-provider refresh, leases, WS distribution and scheduling degrade | Ready is HTTP 200 degraded while PostgreSQL is available |
| PostgreSQL unavailable | reject data operations; no false cache-only authority | Not ready |
| Duplicate/concurrent refresh | unique key + conflict-safe fetch; publish only for created row | No |
| Cache write fails | return committed row, log | No |
| WebSocket publish fails | row remains committed; REST later reconciles | No |
| Client disconnect | capped reconnect, resubscribe, REST resync | No |
| LLM unavailable | persist visible failed run; weather dashboard unaffected | No |
| Invalid/prompt-injection input | reject/contain; only fixed tools and validated args | No |
| Tool failure/no data | explicit error/abstention; no fabricated answer | No |

Liveness means the process event loop responds without checking dependencies. Readiness requires application initialization and PostgreSQL. Healthy PostgreSQL and Redis returns HTTP 200 `healthy`; healthy PostgreSQL with unavailable Redis returns HTTP 200 `degraded`; unavailable PostgreSQL returns HTTP 503 `unavailable`. Weather and LLM providers never gate readiness. Degraded mode preserves database-backed REST access but disables cache, cross-instance WebSocket distribution, refresh coordination, monitoring leases, and Redis-broker jobs. Historical read throttles fail open; real provider refresh does not. Responses expose safe dependency states and limitation codes.

## Patterns selected

| Pattern | Problem and approach | Alternatives / trade-offs / justification |
|---|---|---|
| Query Repository | Complex history, latest, aggregate, export, idempotent insert queries behind weather-specific interfaces | Direct ORM in services is simpler for CRUD; repository is limited to reusable non-trivial queries, avoiding generic duplication |
| Strategy + Adapter | Swap OpenWeather/demo provider; normalize provider payload into typed observation | Conditional calls in views couple business logic; small protocol improves deterministic tests and provider change |
| Factory + explicit DI | Select configured adapters once at composition boundaries | Service locator/custom container obscures dependencies; plain factories/settings are sufficient |
| Service Layer | Reuse refresh/query/chat use cases from DRF, Celery, Channels/tools | Fat views/tasks duplicate resilience logic; modest services are independently testable |
| Publish-Subscribe | Notify selected city subscribers after committed inserts through Channels/Redis | Polling alone is simpler but misses real-time requirement; best-effort notification plus REST reconciliation is honest |
| Cache-Aside | `weather:latest:v1:{city_id}`, TTL 300s; read-through service, best-effort write, no destructive invalidation needed for immutable rows | Write-through couples persistence to Redis; cache-aside tolerates Redis failure and makes PostgreSQL authoritative |
| Typed Command/Tool Registry | Fixed tools, Pydantic arguments, allowlists, bounded execution | Dynamic registration/arbitrary SQL is unsafe; explicit tools provide auditability and deterministic calculations |

## Patterns rejected

- Generic CRUD repositories/unit-of-work: duplicate Django ORM/transactions without measurable value.
- Microservices/event sourcing/CQRS: operational complexity exceeds five-day scope and event durability needs.
- Custom DI framework/service locator: hidden dependencies and extra concepts.
- RAG/vector database/LangChain: structured relational data needs constrained queries and exact aggregation.
- Durable event bus: WebSocket events are invalidations; PostgreSQL plus REST reconciliation meets consistency needs.
- Global frontend store: TanStack Query plus local state covers server/UI state.

## Trade-offs and decisions requiring approval

1. OpenWeather is the approved proposed production adapter; account quota/terms must still be verified before Phase 2. Demo mode prevents credentials from blocking foundation startup.
2. Phase 7.2 cloud provisioning, the seven-day operating budget and teardown need separate human approval.

