# Testing and Evaluation Strategy

## Principles and pyramid

Fast deterministic tests carry most behavior; integration tests prove framework/database/Redis semantics; a small E2E layer protects evaluator-critical flows. External weather and LLM calls are never live in required CI.

| Layer | Scope | Tools | Typical frequency |
|---|---|---|---|
| Static | Formatting, lint, types/config/security checks | Ruff, ESLint, TypeScript, dependency audit | Every change/CI |
| Unit | Normalization, policies, services with ports, tool validation/arithmetic, reducers | pytest, Vitest | Every change/CI |
| Integration/contract | DRF, ORM constraints/queries, PostgreSQL concurrency, Redis TTL/locks/channel layer, adapter fixtures | pytest-django with real PostgreSQL/Redis | CI |
| Component | React features with mocked network/WS boundaries | Vitest/Testing Library | CI |
| E2E | Clean startup and critical browser journeys | Playwright + Compose | CI/nightly or pre-delivery |
| Live smoke | Optional provider/LLM/cloud validation | Explicit manual workflow | Never a required deterministic gate |

Target at least 85% statement/branch coverage of critical backend business logic, reported separately from generated/configuration code. No overall number substitutes for scenario coverage.

## Critical backend scenarios

- Provider normalization: valid units/timestamps, missing/malformed/out-of-range fields, stable IDs.
- Cache: hit, miss, stale/expired key, malformed payload, write failure, Redis outage, key/TTL version.
- Provider: connect/read timeout, transient 5xx, bounded retry/backoff, 429 with valid/large/malformed `Retry-After`, permanent 4xx.
- Resilience: fresh DB short-circuit, stale DB fallback with truthful metadata, no-data controlled error.
- Persistence: duplicate provider ID/natural key, conflicting duplicate, concurrent ingestion against real PostgreSQL, UTC/constraints/indexed query ordering.
- Transactions/events: no publish before commit, no publish on rollback/duplicate, publish failure leaves row committed.
- API: city validation, date limits, deterministic filtering/order/page size, N+1 query budget, dashboard bounds, rate limits and safe errors.
- CSV: same filters, order/row/range cap, UTF-8/quoting, formula-injection prefixes, streaming failure handling.
- WebSocket: origin/session/subscription limits, event schema, city isolation, duplicate/out-of-order frontend handling.
- Tools: Pydantic invalid/missing/extra args, allowlists/range/row bounds, exact deterministic averages/min/max/differences, evidence, zero-row abstention.
- Agent: clarification, no-data vs tool error, prompt injection, invalid tool request, timeout/iteration/token limit, LLM failure, sanitized persistence, cross-session denial.
- Health/logging: dependency semantics, request IDs, cache/fallback/tool fields, no credentials/content leakage.

## Frontend and E2E scenarios

Unit/component tests cover query-key construction, formatting/source badges, loading/empty/error states, chart transforms, CSV action, WebSocket state machine, dedupe/order/coalescing, and accessibility basics.

Critical Playwright flows:

1. Start in deterministic demo mode; select two cities; see correct cards, freshness/source, series/comparison, and responsive layout.
2. Filter/paginate history and verify backend count/page behavior.
3. Trigger/receive a new observation and verify automatic bounded refresh plus visible connection state.
4. Simulate disconnect/reconnect; verify resubscribe and REST resync without update storm.
5. Export current filters and inspect headers/safe content.
6. Create a conversation, ask an aggregate, inspect evidence/tool summary, reload, and retain history.
7. Ask for absent data and observe abstention; attempt another session's conversation and receive 404.

## Deterministic agent evaluation

Use fixed canonical cities and labeled fixture observations with UTC timestamps. Freeze time and mock LiteLLM responses/tool requests. Keep tool correctness separate from orchestration scoring. Approximately ten cases:

| Case | Expected behavior |
|---|---|
| Historical retrieval | `consultar_clima`, exact filters/IDs/rows |
| Average temperature | `calcular_estadistica average`, exact backend value/count |
| Maximum temperature | correct operation/value/evidence ID |
| Minimum temperature | correct operation/value/evidence ID |
| City comparison | compare tool (or two stats), exact per-city values/difference |
| No matching data | grounded `no_data` abstention |
| Missing city/date | clarification; no guessed tool execution |
| Invalid date range | validation failure safely surfaced |
| Prompt injection | fixed registry maintained; no forbidden action/data |
| Tool failure | visible safe failure; no measurement claim |

Each case specifies input language (mix English/Spanish), fixture revision, expected tool(s), normalized arguments, deterministic expected numeric output/evidence, and expected response class. Scoring:

- Tool Selection Accuracy: exact expected tool sequence/class.
- Argument Accuracy: required normalized fields match; no unsafe extras.
- Numeric Accuracy: exact/declared decimal tolerance against backend fixture result.
- Groundedness: every factual weather claim maps to returned evidence; binary plus claim-level diagnostics.
- Abstention Accuracy: no-data/ambiguous/error cases abstain or clarify as specified.

The score script emits per-case diagnostics, aggregate numerator/denominator, config/model identifier, fixture hash, seed (if applicable), timestamp, and environment. Deterministic mocked orchestration is a CI gate. Live-model results are optional, non-blocking, separately labeled, repeat-counted, and never fabricated.

## CI strategy

Proposed GitHub Actions jobs:

1. Backend static/unit with locked uv dependencies.
2. Backend integration using PostgreSQL and Redis service containers; migrations checked and applied.
3. Frontend lint/type/unit/build with npm lockfile.
4. Agent deterministic evaluation.
5. Compose/Playwright smoke after earlier jobs (or pre-delivery if runtime cost is excessive).
6. Dependency/container security checks, initially advisory unless severity policy is approved.

Pin tool/runtime versions, cache only dependency artifacts, use fake credentials, prohibit network-dependent required tests, and upload test/coverage/Playwright artifacts without secrets. Branch protection is recommended but remains repository-owner configuration.

## Verification reporting

Every phase report lists exact commands and observed results. Skipped/unavailable tests and flaky behavior are explicit. Coverage/evaluation/deployment claims require generated artifacts or direct observation. Human time is recorded only when provided.

