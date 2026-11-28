# ADR-005: Local and Google Cloud Deployment Strategy

- Status: Cloud deployment prepared locally in Phase 7.1; provisioning approval pending
- Date: 2026-11-24

## Context

Evaluation requires one-command Docker Compose and must not depend on Google Cloud. A protected public deployment is bonus. Cloud Run is request-driven and unsuitable for persistent Celery Beat; WebSockets and Redis must work across instances.

## Decision

Locally, Compose runs frontend, ASGI backend, PostgreSQL, Redis, Celery worker, and Beat. Cloud Run uses a single Basic-auth gateway serving static React and forwarding authenticated REST and WebSocket requests to the IAM-restricted Django service. The gateway injects a metadata ID token for the backend audience. Cloud SQL uses the IAM-authenticated Unix socket, and Memorystore uses private VPC egress with AUTH and TLS. Cloud Scheduler uses OAuth to start a bounded Cloud Run Job. Run migrations as a separate one-off job before importing a verified weather-only snapshot. Retain the verified Groq and OpenWeather adapters. Secret Manager, Artifact Registry, and Cloud Logging supply deployment services. The [runbook](../../infra/cloud/README.md) defines the collection cutover and approval gate.

## Alternatives

- Cloud-only dependencies locally: breaks assessment portability.
- Beat inside Cloud Run request service: unreliable lifecycle and duplicate scheduling.
- GKE: flexible but excessive cost/operations.
- Managed Celery platform: additional vendor and topology without assessment value.
- Single E2-medium running Compose behind a TLS gateway: lower fixed cost with more operator responsibility and a single failure domain.
- Terraform immediately: reproducibility benefit, but lower priority than complete application/docs.

## Consequences

Business logic stays identical while execution topology differs. Cloud adds VPC, connection pooling, WebSocket timeout/reconnect, IAM, cost, teardown, and migration concerns. No resource is provisioned or cost assumed until explicit approval; Terraform is last-priority optional scope.

