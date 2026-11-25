# ADR-004: Typed Agent Tools over RAG

- Status: Accepted for implementation
- Date: 2026-11-24

## Context

Weather history is structured relational data requiring exact filters, aggregation, evidence, and abstention. The LLM must not invent values or execute unrestricted operations.

## Decision

Use LiteLLM for provider-neutral orchestration and a fixed typed registry of Pydantic tools: `consultar_clima`, `calcular_estadistica`, and optionally `comparar_ciudades`. Tools invoke bounded weather query services; backend/database performs arithmetic. Allowlist metrics/operations, cap date ranges/rows/iterations (five), sanitize results, persist safe audit metadata, and render numeric results directly from tool output where possible.

## Alternatives

- RAG/vector search: approximate retrieval is unnecessary and weaker for numeric truth.
- LangChain: provides orchestration but adds abstraction/dependencies beyond the small loop.
- Arbitrary SQL tool: flexible but unacceptable security and data-boundary risk.
- LLM-only answers: cannot guarantee arithmetic or grounding.

## Consequences

Tools are deterministic, testable, auditable, and provider-neutral. Natural-language flexibility is limited to supported intents and requires clarification/abstention. Schema changes require explicit tool evolution, which is desirable control.

