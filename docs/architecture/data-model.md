# Data Model

## Entity relationship model

```mermaid
erDiagram
    CITY ||--o{ WEATHER_DATA : has
    ANONYMOUS_SESSION ||--o{ CONVERSATION : owns
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ AGENT_RUN : executes
    MESSAGE o|--o{ AGENT_RUN : triggers
    AGENT_RUN ||--o{ TOOL_CALL : invokes

    CITY {
      uuid id PK
      string name
      string normalized_name
      char country_code
      decimal latitude
      decimal longitude
      string provider
      string provider_city_id
      datetime created_at
    }
    WEATHER_DATA {
      bigint id PK
      uuid city_id FK
      decimal temperature_c
      smallint humidity_percent
      decimal wind_speed_mps
      datetime timestamp
      datetime ingested_at
      string provider
      string provider_observation_id
    }
    ANONYMOUS_SESSION {
      uuid id PK
      bytes token_digest UK
      datetime created_at
      datetime expires_at
      datetime last_seen_at
    }
    CONVERSATION {
      uuid id PK
      uuid session_id FK
      string title
      datetime created_at
      datetime updated_at
    }
    MESSAGE {
      uuid id PK
      uuid conversation_id FK
      enum role
      text content
      datetime created_at
    }
    AGENT_RUN {
      uuid id PK
      uuid conversation_id FK
      uuid input_message_id FK
      enum status
      string model_identifier
      smallint iterations
      integer duration_ms
      string error_code
      datetime created_at
      datetime completed_at
    }
    TOOL_CALL {
      uuid id PK
      uuid agent_run_id FK
      string tool_name
      json validated_arguments
      json sanitized_result
      enum status
      integer duration_ms
      string error_code
      datetime created_at
    }
```

## City

Canonical identity is provider-independent coordinates plus country: normalized `country_code` (ISO 3166-1 alpha-2), latitude/longitude rounded to fixed six-decimal precision. The unique constraint is `(country_code, latitude, longitude)`. Display `name` is not identity because city names collide. `(provider, provider_city_id)` is conditionally unique when an identifier exists. Search uses `normalized_name` plus `country_code`; API clients submit a UUID, not a free-text city, after selection.

Validation: latitude `[-90, 90]`, longitude `[-180, 180]`, uppercase two-letter country, trimmed bounded names/provider fields. Provider resolution upserts a canonical city but conflicting provider IDs fail visibly rather than merge silently.

## WeatherData

The model retains the assessment's logical fields while using an FK for unambiguous city identity:

- `temperature_c`: Celsius decimal, practical constraint `[-100, 70]`.
- `humidity_percent`: integer `[0, 100]`.
- `wind_speed_mps`: metres/second decimal `[0, 150]`.
- `timestamp`: provider observation time in UTC, required and not materially in the future (application validation with small clock-skew tolerance).
- `ingested_at`: server insertion time in UTC, immutable.
- `provider` and optional `provider_observation_id`: provenance/idempotency evidence.

Provider adapters normalize Kelvin/Fahrenheit to Celsius and wind units to m/s before persistence using documented decimal rounding. Raw payloads are not retained by default, reducing exposure/coupling.

### Uniqueness and idempotency

- Primary natural fallback: unique `(city_id, provider, timestamp)`.
- When stable provider observation IDs exist: conditional unique `(provider, provider_observation_id)`.
- Insert uses a short atomic transaction and conflict-safe `get_or_create`/database constraint handling. Concurrent winners return the existing row; only a genuinely created row schedules an `on_commit` event.
- Same city/provider/timestamp with different normalized values is logged as a data conflict and does not overwrite immutable history automatically.

### Indexes and query shape

- B-tree `(city_id, timestamp DESC, id DESC)` supports latest/history keyset ordering and date filters.
- B-tree `(timestamp DESC)` supports bounded operational retention/export queries.
- Unique indexes above also support conflict detection.
- Dashboard queries fetch selected cities in one bounded query and use aggregation/window/subquery techniques; no per-row city query (`select_related`) and no N+1 loops.

Default REST pagination remains page-number pagination for assessment clarity with deterministic order `-timestamp,-id`; maximum page size 100. Deep export/analytics use bounded date windows, not unbounded offsets.

## Agent persistence

The Django anonymous session cookie identifies the owner; `Conversation` stores a salted HMAC digest of the session key, not the raw key. Every conversation/message/run query is scoped by that digest. IDs alone never authorize access. Public deployment layers authenticated identity above this same ownership boundary.

`Message` stores user-visible content/role, optional client message UUID and timestamp. `AgentRun` stores status/model/timing/iteration/safe-error metadata and token usage only when actually returned by LiteLLM. `ToolCall` stores one fixed tool name, validated arguments, sanitized results, status, duration and safe error category. API keys, authorization headers, raw provider responses, and hidden reasoning are never stored or exposed. Credential-like user substrings are redacted before persistence and model context. Conversation retention is not automated and must be decided before public deployment.

```mermaid
erDiagram
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ AGENT_RUN : executes
    MESSAGE ||--o| AGENT_RUN : input
    AGENT_RUN ||--o{ TOOL_CALL : records
```

- `Conversation`: UUID primary key, indexed session HMAC digest, title, created/updated timestamps.
- `Message`: UUID, conversation FK, role, content, nullable idempotency UUID, timestamp. Conditional unique `(conversation_id, client_message_id)` and chronological index `(conversation_id, created_at)`.
- `AgentRun`: UUID, conversation FK, one-to-one input message, status, model ID, iteration count, duration, safe error code, optional actual token usage and lifecycle timestamps. Indexed `(conversation_id, status)`.
- `ToolCall`: UUID, run FK, allowlisted tool name, validated args JSON, sanitized result JSON, status, duration, safe error code. Indexed `(agent_run_id, created_at)`.

A conversation row lock serializes sends. An abandoned running record older than configured timeout plus grace is marked failed. The initial message/run transaction commits before an external LLM call begins.

## Freshness and provenance semantics

`timestamp` is measurement age; `ingested_at` is pipeline latency. A response envelope includes:

- `source`: `provider`, `cache`, `database_fallback`, or `demo`.
- `observation_timestamp`, `ingested_at`, `age_seconds`, `freshness_ttl_seconds`, `is_stale`.
- Optional `fallback_reason` as a safe code.

Freshness is computed server-side from observation time and configured 300-second TTL, never from the browser clock alone. Database fallback may be old and must set `is_stale=true`. Demo records/provider are visibly labeled and isolated; no synthetic data is silently substituted.

## Retention

No automatic weather deletion is planned during the assessment. A future retention job may archive/delete only by explicit policy and after export/agent implications are reviewed. Agent sessions/messages/tool results should have a configurable expiration (recommended 30 days for a public demo) and a cleanup job. Monitoring leases are ephemeral Redis state, not a relational entity. Retention values require approval before implementation.

