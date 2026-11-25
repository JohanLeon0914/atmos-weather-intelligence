# ADR-001: Modular Monolith over Microservices

- Status: Accepted for implementation
- Date: 2026-11-24

## Context

ATMOS must deliver backend, frontend, resilience, real-time behavior, an optional agent, tests, and deployment evidence in five days. Weather and agent capabilities have distinct rules, but share identity, persistence, deployment, and weather queries.

## Decision

Use one Django ASGI deployment organized into `weather` and `agents` business modules. Keep delivery/infrastructure dependencies pointing toward application services and typed domain ports. The agent consumes the weather query service rather than accessing unrestricted ORM/SQL. Extract shared infrastructure only after concrete duplication.

## Alternatives

- Microservices: stronger independent deployment, but adds network contracts, distributed failures, observability, and deployment overhead without required scale.
- Unstructured monolith: fast initially, but encourages fat views/tasks and duplicated workflow.
- Full clean-architecture framework: explicit boundaries, but excessive ceremony for Django and the deadline.

## Consequences

One deployable and transaction boundary simplifies local/cloud operations and consistency. Module boundaries remain testable but are enforced by conventions/tests rather than the network. Independent scaling is limited; later extraction remains possible if measured needs justify it.

