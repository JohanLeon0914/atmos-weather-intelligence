# ADR-002: Weather Caching and Freshness Strategy

- Status: Accepted
- Date: 2026-11-24

## Context

Current-weather reads must be responsive and quota-conscious, Redis caching is mandatory, provider failures require database fallback, and stale data must never look fresh.

## Decision

Use cache-aside Redis keys `weather:latest:v1:{city_id}` with configurable default TTL 300 seconds. Freshness derives from provider observation time. On miss/stale/corruption, consult latest DB data, call the provider only when refresh is needed, persist idempotently, then update cache best-effort. Provider failure returns the latest DB row with `source=database_fallback` and `is_stale=true`, or a controlled no-data error. Short token-owned Redis locks reduce stampedes; constraints resolve races. Redis failure bypasses cache/locks. Monitoring uses an approved configurable 30-minute lease; dashboard renewal changes lease interest only and never directly calls the provider.

## Alternatives

- Write-through: stronger cache synchronization but makes Redis part of the write path.
- Cache provider payload only: leaks vendor format into the application.
- Serve stale cache without metadata: violates transparency.
- Long-lived cache: reduces quota but undermines real-time expectations.

## Consequences

PostgreSQL stays authoritative and cache failure cannot corrupt observations. Some duplicate provider calls are possible when Redis fails; provider concurrency/rate limits and database uniqueness bound damage. Every caller must propagate source/freshness metadata. Readiness remains HTTP 200 `degraded` while PostgreSQL works, with caching, WebSocket distribution, monitoring locks/leases, and Redis-broker jobs reported as limited.

