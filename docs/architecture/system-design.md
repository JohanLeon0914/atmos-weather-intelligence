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

The optional cloud design keeps identical use cases/adapters. Separate Cloud Run services host frontend and backend; backend WSS connections use a configured request timeout and clients reconnect before/after termination. Cloud SQL is authoritative; Memorystore supplies cache/channel distribution across instances. Secret Manager injects credentials. Artifact Registry stores images and Cloud Logging receives structured stdout. Cloud Scheduler sends authenticated requests to a protected internal refresh endpoint or starts a Cloud Run Job; ordinary request-driven Cloud Run instances do not run persistent Beat. Migrations run as a one-off authenticated job before traffic. VPC connectivity is required for Memorystore; Cloud SQL pooling/concurrency are capped.

```mermaid
flowchart TB
    User --> Auth[Authenticated public edge]
    Auth --> FE[Cloud Run frontend]
    Auth --> BE[Cloud Run backend HTTP/WSS]
    BE --> SQL[(Cloud SQL PostgreSQL)]
    BE --> MEM[(Memorystore Redis)]
    BE --> Vertex[Vertex AI via LiteLLM]
    BE --> Wx[Weather provider]
    Scheduler[Cloud Scheduler] -->|OIDC| Refresh[Protected endpoint or Cloud Run Job]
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

A city becomes monitored when selected/refreshed. Redis stores a sorted-set lease with last-interest time; the approved configurable default lease is 30 minutes. Active dashboard sessions renew the lease without triggering provider requests. Beat refreshes only non-expired leases in bounded batches, deduplicated by per-city locks. Provider quota budgets and concurrency limits cap each run. On Redis failure, scheduled monitoring pauses safely; direct requests still use DB/provider fallback. Cloud Scheduler uses the same service and lease rules. Lease behavior is implemented in Phase 3, not the foundation.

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

Delivery is best-effort and may duplicate, reorder, or be missed. PostgreSQL and REST are authoritative. Clients subscribe to at most two selected city IDs, use exponential backoff with jitter and a capped delay, stop/reduce retry while offline/hidden, resubscribe, and refetch REST state after reconnect. Connection status is visible. Events contain no claim of durable exactly-once delivery.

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
| Redis unavailable | bypass cache/locks, DB/provider path; WS/scheduling degraded; log | Ready may be degraded; policy decision below |
| PostgreSQL unavailable | reject data operations; no false cache-only authority | Not ready |
| Duplicate/concurrent refresh | unique key + conflict-safe fetch; publish only for created row | No |
| Cache write fails | return committed row, log | No |
| WebSocket publish fails | row remains committed; REST later reconciles | No |
| Client disconnect | capped reconnect, resubscribe, REST resync | No |
| LLM unavailable | persist visible failed run; weather dashboard unaffected | No |
| Invalid/prompt-injection input | reject/contain; only fixed tools and validated args | No |
| Tool failure/no data | explicit error/abstention; no fabricated answer | No |

Liveness means the process event loop responds without checking dependencies. Readiness requires application initialization and PostgreSQL. Healthy PostgreSQL and Redis returns HTTP 200 `healthy`; healthy PostgreSQL with unavailable Redis returns HTTP 200 `degraded`; unavailable PostgreSQL returns HTTP 503 `unavailable`. Weather and LLM providers never gate readiness. Degraded mode preserves database-backed REST access but disables or weakens recent-data caching, cross-instance WebSocket distribution, refresh locks/monitoring leases, and Redis-broker background jobs. Responses expose only safe dependency states and limitation codes.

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
2. Cloud deployment and Vertex usage may incur cost; provisioning and budget approval remain deferred to Phase 7.
3. Basic authentication mechanism for both HTTP and WSS must be selected before Phase 7 (recommended: Identity-Aware Proxy or signed application session; never URL credentials).

