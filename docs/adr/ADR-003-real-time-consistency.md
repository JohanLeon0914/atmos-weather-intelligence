# ADR-003: Real-Time Updates and Consistency

- Status: Accepted for implementation
- Date: 2026-11-24

## Context

The assessment requires WebSocket updates after insert. Publishing before commit can announce nonexistent data; WebSockets can disconnect, duplicate, or reorder events.

## Decision

Use Django Channels with Redis channel layers and city-specific groups. Publish the versioned created event only via `transaction.on_commit` and only for a newly inserted observation. Limit a connection to two subscribed city IDs. Treat events as invalidation/hints: frontend deduplicates, rejects older state, coalesces refetches, reconnects with capped backoff/jitter, resubscribes, and REST-resynchronizes.

## Alternatives

- Polling only: reliable but does not satisfy required real-time channel.
- Publish inside transaction: risks phantom notifications.
- Durable broker/event log: supports replay but adds unjustified operations and delivery machinery.
- Global broadcast: simpler but leaks/over-delivers and scales poorly.

## Consequences

Committed data is never intentionally announced early, and cross-process distribution works through Redis. Delivery is best-effort with possible duplicates or loss; PostgreSQL/REST are the consistency authority. A publisher outage does not roll back data. No outbox is used because REST reconciliation is sufficient for this assessment; a process failure between commit and publish can lose a notification.

