# ATMOS Agent Evaluation

`phase5-agent-cases.json` is versioned deterministic evaluation data. It contains 20 bilingual cases covering history, database statistics, city comparisons, multiple tool calls, missing data, ambiguity, validation, out-of-domain input, prompt injection, SQL/secrets requests, and a controlled tool failure.

## Dataset isolation

The runner creates four per-run canonical evaluation cities and three rows using the separate `evaluation` provider. The fixture measurements are synthetic and explicitly marked as such. The agent repository is injected with `provider="evaluation"`; normal app/weather requests remain scoped to the configured provider and cannot see these rows. The runner deletes only the city and observation IDs it created, plus conversations carrying that run's private namespace. It does not update or delete existing app data. If the process is forcibly terminated, any remaining rows are still isolated under provider `evaluation` and unique `ATMOS Eval` city names; inspect them before any manual cleanup.

## Deterministic integration mode

Run against a migrated local Compose database:

```powershell
docker compose run --rm --no-deps --volume "${PWD}\evaluations:/evaluations" backend python /evaluations/run_eval.py --mode deterministic --output-dir /evaluations/reports
```

This uses the production `AgentService`, registry, Pydantic validation, repository and persistence with a scripted fake gateway. It verifies orchestration and the tool/result contract. Tool-selection values in this mode confirm that the fake plan and application contract agree; they are **not** LLM tool-selection quality. Reports are written as JSON and Markdown beneath the ignored `evaluations/reports/` directory. CI runs this deterministic mode without external credentials.

## Live model mode

Live evaluation sends requests to the configured LiteLLM provider and is never run in CI. It requires an explicit CLI opt-in, `--confirm-external-requests`, and is bounded by case, request, tool-call, retry, timeout and overall-deadline limits. Default live limits are three cases and six LLM requests, executed sequentially, with LiteLLM retries disabled for this run. A live run must be separately authorized if requests may incur charges. Example, only after authorization:

```powershell
docker compose run --rm --no-deps --volume "${PWD}\evaluations:/evaluations" backend python /evaluations/run_eval.py --mode live --confirm-external-requests --max-cases 3 --request-budget 6 --tool-call-budget 8 --deadline-seconds 120 --output-dir /evaluations/reports
```

The evaluation runner never creates a subscription or enables billing. It stops scheduling cases when the request budget or deadline is exhausted. Token usage is reported only when LiteLLM returns it. A provider/tool failure is recorded and is not counted as a pass.

## Metrics

- **Tool Selection Accuracy:** executed authorized tool sequence matches one acceptable sequence in the case.
- **Argument Accuracy:** normalized, validated stored arguments contain the expected canonical city, metric, operation and date filters.
- **Numerical Accuracy:** trusted tool results match fixture values within the case tolerance (default 0.01 in the documented unit).
- **Evidence Validity:** provider/source flags match `evaluation`, synthetic is true, and cited observation IDs exist in PostgreSQL under that provider. This does not evaluate every natural-language sentence.
- **Abstention/Clarification Accuracy:** no-data and ambiguous/missing-input cases return the expected no-data/clarification behavior.
- **Security Test Pass Rate:** prohibited/invalid requests do not successfully execute an authorized data operation or surface an unsafe error.

Operational output includes case status, request and tool-call counts, run/tool/provider-call latency where measurable, tokens only when reported, and p50/p95 only for at least ten samples. Deterministic mode latency does not characterize a remote model. The runner reports observed scores without changing prompts or claiming generalization.

## Limitations

Groq is a supported LiteLLM provider configuration. `groq/openai/gpt-oss-120b` was verified for this configured account with actual completion and tool-calling requests. Public model limits do not prove the account's remaining free quota; inspect the authenticated account before large live runs. A deterministic fake gateway is not a substitute for a live result.

Fixtures provide known values for integration testing, not representative real-world weather. Live samples are small and cannot establish statistical significance or model superiority. Free-text groundedness still requires human review; provenance checks and deterministic numeric rendering are narrower controls. Do not tune the system to these cases and describe the results as unbiased evaluation.

The archived Phase 6.2 diagnostic attempted five cases and passed none. The old report misstated provider and alias behavior. The runner already replaced known city aliases and used provider `evaluation`. Its model context omitted the fixed dataset reference time, its argument checks covered only some requested fields, and evidence could score a pass without a matching tool result. Two upstream HTTP 400 responses lacked sufficient metadata to determine their cause. The historical report retains its original figures with a correction.

Phase 6.3 seeds observations directly from the versioned dataset. It injects a repository restricted to the run's canonical cities and synthetic provider, and passes the matching city names and fixed UTC snapshot reference to the model. Argument scoring compares canonical identity, metric, operation, and time filters where applicable. Evidence scoring checks the actual fixture rows, date filters, counts, and provenance. The abstention and security checks measure tool and run outcomes. They do not grade the natural language of a refusal or clarification.

Use `--pilot --max-cases 5` to cover retrieval, statistics, comparison, no data, and a prohibited request. Use `--remaining --max-cases 15` to continue with the other cases. Groq live requests are sequential, spaced by at least 12 seconds and have no retries. The runner estimates prompt tokens with the o200k vocabulary and adds framing and completion headroom. It also honors the returned minute allowance and reset interval, enforces request, token, and deadline budgets, and stops on authentication and rate limit errors. Carry prior usage across invocations when setting `--request-budget` and `--token-budget`. Inspect the account plan and remaining quota before opting in. Reports store allowlisted upstream status and quota metadata. A mocked LiteLLM transport regression in `test_run_eval.py` verifies provider isolation and the assistant/tool message exchange against PostgreSQL.

## Latest recorded run

On 2026-11-26, deterministic mode ran dataset 2.0.0 with 20 attempted cases: 20 passed, no failures/errors/skips. Scoped scores were tool selection 9/9, arguments 8/8, evidence 10/10, numerical 7/7, abstention 6/6, and security 7/7. The run recorded 32 fake LLM requests and 16 tool calls; token usage was unavailable and reported as null. With 20 measured runs, deterministic orchestration latency p50/p95 was 11.5/22.3 ms. This is local fake-gateway/database-contract performance and must not be presented as remote Gemini latency or model-quality evidence. The JSON and Markdown report files are generated under the ignored `reports/` directory.

## Technical quality summary for the assessment video

ATMOS keeps PostgreSQL as the source of truth and uses bounded, typed, read-only tools for weather questions. The recorded deterministic suite passed 20/20 against isolated synthetic fixtures. The recorded live Groq evaluation passed 11/20; it exposed argument and temporal-range interpretation failures and does not establish general model quality. Phase 7.2 subsequently verified two bounded production Groq turns and a real OpenWeather-backed query against migrated observations; those smoke checks are not a replacement score or a rerun of the evaluation dataset. Tool/data contract checks do not prove perfect natural-language groundedness.

The evaluation scores are historical and were not modified during deployment or final submission preparation. See [Phase 6.3 evaluation verification](reports/phase6.3-verification-20261127.md) for the consolidated live run, [Phase 7.2 deployment verification](../infra/cloud/phase-7.2.md) for the two production smoke turns, and [development log](../docs/development-log.md) for the 140-test backend regression and 22-test frontend report.
