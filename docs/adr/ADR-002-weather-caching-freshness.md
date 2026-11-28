# ADR-002: Weather Caching and Freshness Strategy

- Status: Accepted
- Date: 2026-11-24

## Context

Current-weather reads must be responsive and quota-conscious, Redis caching is mandatory, provider failures require database fallback, and stale data must never look fresh.

## Decision

Use cache-aside Redis keys `weather:latest:v1:{city_id}` with configurable default TTL 300 seconds. Freshness derives from provider observation time. On miss/stale/corruption, consult latest DB data, call the provider only when refresh is needed, persist idempotently, then update cache best-effort. Provider failure returns the latest DB row with `source=database_fallback` and `is_stale=true`, or a controlled no-data error. Token-owned Redis locks reduce stampedes; constraints resolve races. If Redis coordination is unavailable, real provider requests are suppressed and the service returns persisted fallback or a controlled error. Monitoring uses an approved configurable 30-minute lease; renewal changes lease interest and never directly calls the provider.

## Alternatives

- Write-through: stronger cache synchronization but makes Redis part of the write path.
- Cache provider payload only: leaks vendor format into the application.
- Serve stale cache without metadata: violates transparency.
- Long-lived cache: reduces quota but undermines real-time expectations.

## Consequences

PostgreSQL stays authoritative and cache failure cannot corrupt observations. Historical reads fail open if Redis-backed throttling is unavailable, but external refresh fails closed to avoid uncontrolled provider traffic. Demo refresh can continue without external quota. Every caller propagates source/freshness metadata. Readiness remains HTTP 200 `degraded` while PostgreSQL works, with caching, WebSocket distribution, refresh coordination, monitoring leases, and Redis-broker jobs reported as limited.

