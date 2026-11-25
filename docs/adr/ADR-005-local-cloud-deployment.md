# ADR-005: Local and Google Cloud Deployment Strategy

- Status: Local strategy accepted; cloud implementation optional and approval-gated
- Date: 2026-11-24

## Context

Evaluation requires one-command Docker Compose and must not depend on Google Cloud. A protected public deployment is bonus. Cloud Run is request-driven and unsuitable for persistent Celery Beat; WebSockets and Redis must work across instances.

## Decision

Locally, Compose runs frontend, ASGI backend, PostgreSQL, Redis, Celery worker, and Beat with health checks, volumes, environment configuration, and deterministic migrations. In cloud, deploy frontend/backend to Cloud Run; Cloud SQL stores data, Memorystore supplies cache/channel layers, Scheduler invokes an authenticated refresh endpoint or Cloud Run Job, Vertex AI is reached through the same LiteLLM port, and Secret Manager/Artifact Registry/Cloud Logging provide platform services. Run migrations as a one-off job. Require authentication for HTTP/WSS and private Redis connectivity.

## Alternatives

- Cloud-only dependencies locally: breaks assessment portability.
- Beat inside Cloud Run request service: unreliable lifecycle and duplicate scheduling.
- GKE: flexible but excessive cost/operations.
- Managed Celery platform: additional vendor and topology without assessment value.
- Terraform immediately: reproducibility benefit, but lower priority than complete application/docs.

## Consequences

Business logic stays identical while execution topology differs. Cloud adds VPC, connection pooling, WebSocket timeout/reconnect, IAM, cost, teardown, and migration concerns. No resource is provisioned or cost assumed until explicit approval; Terraform is last-priority optional scope.

