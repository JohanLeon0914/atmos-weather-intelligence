# ATMOS AI agent architecture

## Scope and grounding

ATMOS AI answers questions about historical weather observations persisted in PostgreSQL. It has no forecast source. The configured `WEATHER_PROVIDER` scopes every query so synthetic demo rows cannot be mixed with OpenWeather rows. Synthetic results and generated answers carry an explicit demo disclosure.

Typed tools were selected instead of RAG because the source is structured, relational, and requires exact filters and deterministic arithmetic. No embeddings, vector database, arbitrary SQL, shell, user-selected URL, or dynamic tool registration is used.

## Composition and patterns

`AgentService` is the bounded application service. A fixed `ToolRegistry` validates Pydantic argument schemas and tool-specific Pydantic result schemas, dispatches only three `ToolDefinition` commands, and uses the weather-specific query repository. `LiteLLMGateway` is the provider adapter. `build_llm_gateway()` is the plain factory and rejects unconfigured models. The service accepts an injected gateway and registry for deterministic tests; the fake gateway is never selected by production configuration.

| Pattern | Problem | Approach | Alternative and trade-off |
|---|---|---|---|
| Adapter + Strategy | Provider-specific chat completion behavior | LiteLLM is isolated behind `LLMGateway`; `LLM_MODEL` selects provider behavior | Provider calls in orchestration would couple tests and business rules |
| Factory + DI | Keep credentials/model composition out of business logic | Plain `build_llm_gateway`, constructor injection | A custom container/service locator adds indirection without value |
| Command + fixed registry | Restrict model-requested operations | Three explicit typed handlers, Pydantic validation, bounded result schemas | Dynamic tool registration and arbitrary SQL are not allowed |
| Query repository | Reuse validated city resolution, provider-scoped history and aggregates | Weather-specific ORM queries and database aggregation | Generic CRUD repository would duplicate Django ORM |
| Service layer | Reuse one orchestration flow behind REST | Synchronous bounded `AgentService.execute` | Async jobs/streaming are deferred; synchronous requests have a bounded total deadline |

## Tools

### `consultar_clima`

Arguments: exactly one of `city_id` or `city_name`; optional country code when using a name; optional timezone-aware `from_timestamp` and `to_timestamp` supplied together; maximum 31 days; `limit` 1-100; `order` asc/desc. Name resolution is accent/case normalized and returns clarification candidates when ambiguous. Results include canonical city, applied filters, bounded observation rows, count, provider, synthetic flag and observation-ID evidence.

### `calcular_estadistica`

Arguments include one city reference, metric (`temperature_c`, `humidity_percent`, `wind_speed_mps`), aggregation (`average`, `minimum`, `maximum`) and a required timezone-aware range capped at 31 days. PostgreSQL performs the aggregation. Values are rounded to two decimal places with decimal `ROUND_HALF_UP`. Average means the arithmetic mean of stored observations, not a time-weighted average. Empty aggregates return `no_data` and `value: null`.

### `comparar_ciudades`

Arguments include two distinct city names with optional country codes, one supported metric/aggregation and one shared bounded range. The repository computes both values and city 1 minus city 2. Each city can independently have no data; in that case the total status is `no_data` and the difference is null. Comparisons are descriptive, not significance or causality claims.

## Execution, budgets and evidence

Each incoming message is validated and persisted before external model calls. The transaction that creates user message and run closes before orchestration starts. At most five iterations and eight tool calls are configured by default; each LiteLLM request has a timeout, retry cap, output-token limit, and the run has a total deadline. Context is limited to the latest twelve messages. Identical normalized tool calls are detected. No database transaction is held open during LLM requests.

Only validated tool executions can create evidence and persisted `ToolCall` traces. Assistant numeric responses are rendered from backend results; model-authored numeric content is not persisted as a verified answer. Clarifications, no-data responses and safe failures are distinguished. Prompt instructions are not treated as a security boundary. Natural-language interpretation can still select a semantically wrong but syntactically valid tool request; grounded tool validation limits impact, but does not guarantee perfect hallucination prevention.

LiteLLM SDK is pinned in `backend/pyproject.toml`/`uv.lock`. Local model default is `gemini/gemini-2.5-flash`; a blank `GEMINI_API_KEY` means explicitly unavailable. Vertex AI can use a `vertex_ai/...` model with ADC or project/location configured; cloud identity/permissions are a later deployment decision. Tests inject `FakeLLMGateway`; production never falls back to it. No live paid provider call is part of routine tests.

Groq is also supported without changing orchestration: set `LLM_MODEL=groq/openai/gpt-oss-120b` and configure `GROQ_API_KEY`. The gateway chooses the credential by model prefix, and an absent credential reports the agent unavailable. Groq's public catalog documents GPT-OSS 120B local function calling; per-account access and free quota still require a credentialed check. Keep retries disabled or low for evaluation and honor request budgets. Do not enable Groq-hosted built-in code/browser tools; ATMOS only sends its explicit local weather tool schemas.

## Persistence and isolation

`Conversation` stores an HMAC digest of the Django anonymous session key, not the raw key. Every read/write filters by that digest; a conversation UUID alone grants no access. `Message` stores user/assistant text, `AgentRun` stores bounded execution status, model, durations and token usage only when returned by LiteLLM, and `ToolCall` stores validated arguments and sanitized bounded results. Hidden reasoning and credentials are not persisted. Tool/result fields never contain raw provider exception text. Messages are capped at 4,000 characters, JSON bodies at 8 KiB, and history is paginated. A unique per-conversation client message ID supports idempotent replay; a row lock prevents overlapping active runs.

Agent requests fail closed if Redis-backed rate limiting is unavailable. The session cap defaults to eight requests per minute. Provider failure is a safe failed run; there is no scripted/fake fallback. Browser REST requests use same-origin session cookies and CSRF tokens.

## REST contract

- `GET /api/v1/conversations/`: current session page and safe agent availability/model status.
- `POST /api/v1/conversations/`: creates a conversation in the current session; optional title.
- `GET /api/v1/conversations/{uuid}/messages/`: paginated chronologically ordered messages with run and sanitized tool summaries.
- `POST /api/v1/conversations/{uuid}/messages/`: `{content, client_message_id}`; returns persisted user/assistant messages, terminal run, traces and evidence. A failed provider run returns a safe response and HTTP 503. Invalid input is 400, foreign/nonexistent IDs are 404, concurrent submission is 409, throttling is 429, unavailable limiter is 503.

The frontend renders response strings as React text, provides conversation history and displays expandable validated tool inputs, status, duration, result and evidence. It displays an unavailable state when no credential is configured.

## Verification boundaries

Automated tests use deterministic fake LLM responses and real PostgreSQL/Redis integration services. These prove schema, tool, session, persistence and orchestration behavior, not actual Gemini/Vertex availability or model quality. Live provider verification requires an explicitly authorized credentialed smoke test. Phase 6 owns the evaluation runner and model comparisons; this phase only supplies initial cases.

## Phase 6 evaluation

The reproducible evaluation contract and CLI are in `evaluations/README.md` and `evaluations/run_eval.py`. Fixture rows use a separate `evaluation` provider and per-run city identities; they are synthetic, temporary and cleaned up by exact IDs. The repository supports explicit provider/provenance injection for this isolated use; normal composition continues to use `WEATHER_PROVIDER`. The deterministic gateway exercises `AgentService`, persistence and tools but does not measure model quality. Live mode requires an explicit CLI switch, sequential request budget, no LiteLLM retries, a deadline, and separately authorized external use. Evidence scoring checks stored IDs/provider flags, not complete free-text groundedness.

The checked-in example names `gemini/gemini-2.5-flash`. Before the final backend recreation the safe settings probe reported that label; afterward the conversations API reported `gemini/gemini-3.5-flash`, so the current local runtime model label is 3.5 Flash. Key presence was checked without reading values. Phase 6 did not call Gemini, so authentication, tool-call behavior, token usage, and frontend completion against a real model remain unverified pending explicit bounded request authorization. Production never falls back to the fake gateway.

Phase 6.2 adds the Groq LiteLLM adapter path while preserving Gemini and Vertex prefixes. A missing `GROQ_API_KEY` is treated as not configured. Live Groq account/model verification remains pending until the key is supplied and the actual account rate limits are checked. The shared OpenWeather budget is Redis-backed and counts weather calls, each retry attempt, and geocoding requests; it fails closed if Redis is unavailable. Local defaults are 30 attempts/minute and 10,000 attempts/month, below the published OpenWeather Free tier limits, but counters only represent calls made through this ATMOS Redis instance, not other applications using the same account.
