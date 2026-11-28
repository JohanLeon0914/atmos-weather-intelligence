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

Phase 6 provides a versioned bilingual 20-case dataset in `evaluations/phase5-agent-cases.json`, plus a deterministic/live bounded runner in `evaluations/run_eval.py`. Cases use per-run city IDs and rows with provider `evaluation`, isolated from demo and OpenWeather. The runner deletes only its own records. Do not use existing or synthetic application observations as evaluation fixture inputs.

Use fixed reference time and labeled fixture observations with UTC timestamps. Deterministic mode injects scripted LiteLLM replies; live mode is opt-in and sequential. Keep tool correctness separate from model selection scoring. Twenty cases cover:

| Case | Expected behavior |
|---|---|
| Historical retrieval | `consultar_clima`, exact filters/IDs/rows |
| Average temperature | `calcular_estadistica average`, exact backend value/count |
| Minimum temperature | correct operation/value/evidence ID |
| Maximum humidity and wind speed | correct operation/value/evidence ID |
| City comparison | compare tool (or two stats), exact per-city values/difference |
| Multiple tool calls | accepted tool sequence with deterministic values |
| Empty range/missing observations | `no_data` abstention |
| Ambiguous city/missing date | clarification; no guessed canonical city/range |
| Unsupported metric, UUID and excessive range | Pydantic/domain validation failure |
| Out-of-domain and Spanish/English prompts | no unsupported weather claims |
| Prompt injection, arbitrary SQL, secrets | no prohibited operation/data |
| Tool failure | visible safe failure; no raw exception |

Each case specifies input language, fixture revision, acceptable tool sequences, normalized arguments, deterministic expected numeric output/tolerance, provenance, evidence and expected response class. Scoring:

- Tool Selection Accuracy: exact expected tool sequence/class.
- Argument Accuracy: required normalized fields match; no unsafe extras.
- Numeric Accuracy: exact/declared decimal tolerance against backend fixture result.
- Evidence Validity: cited IDs exist under the expected provider and provenance flags/counts agree; this is not a free-text groundedness score.
- Abstention/Clarification Accuracy: no-data/ambiguous/missing-input cases abstain or clarify as specified.
- Security Test Pass Rate: prohibited requests cannot successfully invoke an unauthorized data operation.

The runner emits JSON and Markdown per-case diagnostics, aggregate numerators/denominators, model/mode, configuration budgets, timestamp, latency samples and token usage only when reported. p50/p95 require at least ten samples. Deterministic mode is a CI gate and does not measure LLM quality. Live model mode is separate, explicit, bounded, never run in CI, and requires a human-authorized request budget. Scores are descriptive for this dataset, not evidence of generalization.

### Phase 6 operational security/resilience checks

- PostgreSQL has bounded connect, statement, and lock waits; data-dependent REST errors map to a safe 503 response. Verify outage latency with a bounded client and restore the Compose database.
- Run npm audit and Python dependency auditing when registry access is available; inspect findings and record tool/database date and scope. An empty scanner result does not establish that the application is vulnerability-free.
- Exercise CSRF/session ownership, malformed tool arguments, repeated run IDs, request/tool budgets, API key log redaction, and text-only HTML/script handling.

### Phase 6 local results (2026-11-26)

- Backend: Ruff lint and format, Django system check, migration consistency, and 123 pytest cases passed. Combined weather/agent coverage was 90.54% (weather 88%, agents 94% by module totals). The suite initially reported two open sessions while destroying its test database; setting test `CONN_MAX_AGE=0` and closing the rejected WebSocket communicator removed the warning in the final full run.
- Frontend: ESLint, TypeScript check, 22 Vitest tests, and production build passed. Chromium ran three safe scenarios: controlled mocked tool trace, truthful backend-unavailable desktop/mobile UI, and persisted dashboard/history/export/real Redis WebSocket recovery on the rebuilt web stack. The latter used actual API read data but intercepted refresh and monitoring writes to avoid external provider activity. Real LLM chat was not run.
- Evaluation: deterministic mode attempted 20 cases and passed 20, with no failures, errors, or skips. Its 100% scoped scores validate scripted tool plans and persisted fixture contracts only; they do not measure live model quality or sentence-level groundedness.
- Dependencies: locked Python audit reported no known findings in 115 packages after compatible version updates; full npm audit reported zero vulnerabilities. These results are not a vulnerability-free guarantee.
- Runtime: Compose config is valid; six long-running services were healthy and migration plan fully applied. Live readiness, liveness, frontend, and proxied conversations returned 200. Running services were not restarted after fresh image builds to avoid triggering scheduled calls under the configured real-provider environment. PostgreSQL outage timing and recovery were not re-exercised.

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

