# ATMOS Agent Instructions

## Scope and authority

ATMOS is a five-calendar-day technical assessment. The assessment PDF is the primary requirements source. Preserve human changes and never silently replace assessment requirements with architectural preferences. Work only in the currently approved phase and stop for human approval after reporting that phase.

Phases: 0 Architecture & Planning; 1 Foundation; 2 Weather Data Engine; 3 Real-Time & Resilience; 4 Frontend Dashboard; 5 AI Agent & Tools; 6 Evaluation & Quality; 7 Google Cloud Deployment; 8 Final Delivery.

## Approved architecture and stack

- Pragmatic modular monolith with `weather` and `agents` business modules.
- Backend: Python, Django, Django REST Framework, PostgreSQL, Redis cache, Django Channels, ASGI, optional-but-planned Celery and Celery Beat locally.
- Frontend: React, Vite, TypeScript, Ant Design, Apache ECharts, TanStack Query.
- AI: LiteLLM, configurable `LLM_MODEL`, Gemini proposed locally and Vertex AI in cloud, Pydantic typed tools. No LangChain, vector database, embeddings, RAG, arbitrary SQL, shell, URLs, or executable user input.
- Tooling: uv, npm, Docker Compose, pytest/pytest-django/Ruff, Vitest/ESLint/Playwright, GitHub Actions.
- Cloud: Cloud Run, Cloud SQL, Memorystore, Cloud Scheduler or Cloud Run Jobs, Vertex AI, Secret Manager, Artifact Registry, Cloud Logging. Local operation must never depend on cloud services.

## Engineering rules

- Use Django conventions, SOLID, separation of concerns, dependency inversion, composition, DRY, KISS, and YAGNI.
- Entry points reuse application services. Provider clients are adapters behind typed protocols. Use explicit composition, not a service locator or custom DI framework.
- Repositories are query-focused and use Django ORM; never add generic CRUD repositories.
- Do not hold database transactions open across network calls. Persist idempotently and publish WebSocket events with `transaction.on_commit`.
- Use UTC internally. Provider observation time and ingestion time are distinct. Never invent observations or silently label demo fixtures as real.
- Redis failures degrade gracefully; PostgreSQL remains authoritative. WebSocket events are notifications, not a durable log.
- Readiness is HTTP 200 degraded when PostgreSQL works but Redis does not; PostgreSQL failure returns 503. Weather/LLM providers never gate readiness.
- Approved configurable defaults: 30-minute monitored-city lease, 31-day history/dashboard range, 90-day CSV range, and 50,000 CSV rows. Lease renewal must not trigger provider calls; limit violations must be explicit.
- Use environment configuration and commit no real secret. `.env.example` remains trackable.
- Code, docs, commits, and UI labels are English.

## Coding and security standards

- Type public boundaries and keep functions small and purpose-specific. Validate at transport and domain boundaries.
- Keep CORS, CSRF, allowed hosts, and WebSocket origins restrictive. Use ORM parameters, safe exception mapping, payload/export/range limits, rate limits, and CSV formula-injection protection.
- Isolate anonymous conversations with an opaque, secure session identifier. Public cloud HTTP and WebSocket access require authentication.
- Never log secrets, authorization headers, hidden reasoning, or message content by default. Persist tool arguments/results only after validation and sanitization.
- Document freshness and source; never present stale/fallback data as fresh.

## Testing and verification

- Test provider normalization, cache behavior, provider timeout/429/fallback, Redis failure, idempotency/concurrency, commit-time events, filtering/pagination/export, typed tools, deterministic arithmetic, abstention, and agent failures.
- Use PostgreSQL and Redis integration tests where semantics depend on them; mock external APIs and LLMs in deterministic CI.
- Target at least 85% coverage of critical backend business logic. Coverage is a guide, not a substitute for meaningful assertions.
- Run relevant checks before claiming completion. Never fabricate test, coverage, timing, deployment, or evaluation results.

## Definition of Done for any phase

- Approved deliverables and acceptance criteria are satisfied and traceability is updated.
- Security, failure behavior, documentation, and tests appropriate to the phase are addressed.
- Verification actually performed is reported accurately; known issues and decisions are explicit.
- No work from a later phase is included without approval.
- Human changes are preserved, the worktree is reviewed, and the phase report ends by requesting approval.

