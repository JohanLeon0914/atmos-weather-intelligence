# Frontend dashboard architecture

## Component and data flow

The React application is a single responsive dashboard, organized around the `features/weather` API boundary. Ant Design owns accessible controls and layout primitives; ECharts renders only the chart modules requested by this view. TanStack Query owns REST state. No weather measurements or city identities are seeded in the browser.

```mermaid
flowchart LR
  UI[Dashboard components] --> Q[TanStack Query]
  Q -->|same-origin /api/v1| Vite[Vite dev proxy]
  Vite --> API[Django REST API]
  UI --> WS[Native WebSocket manager]
  WS -->|/ws/weather/| Channels[Django Channels]
  Channels -->|validated event hint| WS
  WS -->|coalesced invalidation / reconnect reconcile| Q
  UI -->|lease renewal / refresh / CSV| API
  API --> DB[(PostgreSQL authoritative data)]
```

`src/features/weather/api.ts` defines the typed HTTP boundary, safe error conversion, request cancellation, server pagination and download behavior. `App.tsx` composes the dashboard controls, current condition cards, analytics, and historical table. `WeatherChart.tsx` registers only ECharts line/bar series, tooltip, legend, grid and canvas renderer, and is loaded lazily.

## TanStack Query policy

- City catalog: keyed by catalog/search term, 5-minute stale time, one bounded retry. Search uses the documented server `search` parameter and requires two characters.
- Dashboard: key includes sorted city IDs, start/end timestamps and interval; 15-second stale time. It uses a 30-second bounded polling fallback only while WebSocket is not connected. The backend request's `AbortSignal` cancels superseded filters.
- History: key includes canonical city ID, date range, page and page size; 30-second stale time. Previous page data remains visible while a replacement page loads. Filters reset to page one.
- Readiness: separate key; checks every 30 seconds. It is not conflated with observation freshness.
- A successful WebSocket subscription and accepted weather event coalesce invalidation and let PostgreSQL/REST reconcile visible data. Cached responses do not reset meteorological observation age.

## WebSocket lifecycle and reconciliation

The native socket connects to same-origin `/ws/weather/`; the browser derives `ws:` or `wss:` from the page origin. Vite proxies HTTP `/api` and `/health` plus WebSocket `/ws` to the backend. Production must route those same paths to the ASGI service.

One socket is opened for the selected pair. The manager sends the versioned `weather.subscribe.v1` message on open and accepts `weather.subscribed.v1` before marking the connection connected. It validates incoming event envelopes, filters unselected cities, deduplicates by event and observation IDs, and rejects out-of-order observations using timestamp then ID. Event invalidation is coalesced for 500 ms.

On close it reconnects with exponential backoff beginning at one second, jitter, and a 30-second maximum delay. Browser offline state pauses retries and online state reconnects immediately. It resubscribes and only reconciles after subscription acknowledgement. Acknowledgement does not mean missed events were replayed. REST dashboard/history state is authoritative; Channels provides best-effort notification only. When the socket is down, dashboard polling is limited to one request every 30 seconds and query retry is bounded.

The delayed microtask before initial socket creation lets React StrictMode's setup/cleanup probe cancel its first effect before opening a connection. Cleanup unsubscribes acknowledged groups, closes the socket, removes visibility listeners and clears reconnect/coalescing timers. Callback refs prevent callbacks from using stale render closures.

## Monitoring and manual refresh

The selected canonical city UUIDs renew the existing `/api/v1/weather/monitor/` lease on selection, every 20 minutes, and when a hidden tab becomes visible. Renewal itself does not call the weather provider. A 409 cap or Redis-related service error is shown as a monitoring warning; it does not hide database-backed reads. Changing selection stops renewal of the previous pair and does not deactivate shared server leases.

Manual refresh posts the selected UUIDs to `/api/v1/weather/refresh/`. Query invalidation follows completion; the UI states that the backend may reuse an observation. CSV downloads the backend response for the selected history city and date range, never constructs a partial client-side export.

## Time series and presentation

The dashboard endpoint supplies a bounded series for exactly the selected pair. The dashboard requests raw data for the last 24 hours and backend hourly aggregates for 7- and 30-day windows. Temperature uses °C, humidity uses percent, wind speed uses m/s, and the current comparison selects one of those units at a time. Points are ordered and plotted without interpolation; empty windows remain empty. Chart labels, table timestamps and cards use the browser's local display timezone; API filters remain UTC RFC 3339.

Cards compute observation age from the provider timestamp against the API's server `generated_at` time, then add elapsed time since that response; the browser receipt time never resets the measurement age. The backend TTL determines stale status, fallback source is always stale, and demo provenance has a separate synthetic label. UI query freshness is independent of observation freshness. Dark theme tokens and a shared blue/amber city palette keep states and comparison colors consistent. At mobile widths the page stacks cards and charts and keeps the wide history table inside its own horizontal scroller.

## Tests and known limits

Vitest/React Testing Library cover dashboard states, demo/fallback labels, server page-size and time-window requests, duplicate city prevention, refresh/export errors, decimal-string API normalization and invalid-number rejection, CSV renderer compatibility, and socket subscription, deduplication, stale-event rejection, reconnect and cleanup. Playwright was run in Chromium against the actual Docker Compose demo API and exercised visible charts, table, actual page-size/city filtering, CSV download, offline/reconnect, Redis degraded history, PostgreSQL unavailable state, and desktop/mobile overflow. Captured screenshots: `docs/screenshots/phase4-dashboard-desktop.png`, `phase4-dashboard-mobile.png`, `phase4-backend-unavailable-desktop.png`, and `phase4-backend-unavailable-mobile.png`. Latest build: main JS 1,018.54 kB (311.05 kB gzip), lazy chart JS 538.94 kB (183.83 kB gzip), CSS 13.40 kB (3.91 kB gzip). The production and chart chunks exceed Vite's default 500 kB warning threshold; the chart chunk remains lazy-loaded.

There is no durable WebSocket replay, authentication UI, or AI chat in this phase. Authentication remains a public-cloud deployment requirement. ECharts remains a lazy-loaded dependency and its production chunk size must be reviewed with each build.
