# Google Cloud deployment and operations

> **Current status:** Phase 7.2 deployed the temporary assessment environment to `atmos-516214` in `us-central1`. The public smoke-test results, verified resource settings, access instructions, cost estimate, and approved retirement procedure are recorded in [phase-7.2.md](phase-7.2.md). This file retains the architecture and operator runbook prepared in Phase 7.1.

This is the prepared topology and deployment procedure. The approved temporary environment, current cost estimate, and operating record are in [Phase 7.2](phase-7.2.md).

## Topology

```mermaid
flowchart LR
    Client["Evaluator browser"] -->|"HTTPS/WSS · Basic auth"| Web["Cloud Run · React and Go gateway"]
    Web -->|"HTTPS · Google ID token for API audience"| API["Cloud Run · Django ASGI"]
    API -->|"Cloud SQL Auth Proxy · Unix socket"| PG[(Cloud SQL PostgreSQL 16)]
    API <-->|"Direct VPC egress · AUTH and TLS"| Redis[(Memorystore Redis 7.2)]
    Scheduler["Cloud Scheduler"] -->|"OAuth · run.jobs.run"| Job["Cloud Run Job · weather batch"]
    Job --> PG
    Job <--> Redis
    Job --> Weather["OpenWeather Free Current Weather"]
    API --> Weather
    API --> Groq["Groq tool calling"]
    Migrate["One-shot migration Job"] --> PG
    Registry["Artifact Registry"] -.-> Web & API & Job & Migrate
    Secrets["Secret Manager"] -.-> Web & API & Job & Migrate
```

The gateway is the only public entry point. It checks Basic credentials before serving the React application, REST, health or WebSocket requests. It requires the same HTTPS Origin for state-changing requests and WebSocket handshakes. Backend ingress uses the default Cloud Run HTTPS endpoint with IAM enforcement. The gateway's dedicated service account is the sole application principal granted `roles/run.invoker` on Django; trusted deployment operators may have access through project roles. The gateway refreshes an audience-bound ID token through the Cloud Run metadata server, replaces client-supplied upstream auth and forwarding headers, and forwards the browser Origin. Django explicitly trusts the gateway's HTTPS scheme only in Cloud Run mode and allows the exact frontend origin for CSRF and Channels. The admin route is outside the gateway's proxy routes. Granting public transport access to the frontend via `allUsers` requires a compatible organization policy. HTTPS terminates at Google. See [service-to-service authentication](https://docs.cloud.google.com/run/docs/authenticating/service-to-service).

Django runs one Uvicorn process per instance on port 8000, with 1 vCPU, 1 GiB RAM, concurrency 8, min 0 and a service-level max of 2. The static gateway uses port 8080, 1 vCPU, 512 MiB, concurrency 12, min 0 and max 2. Both use request-based billing and a 900-second timeout. HTTP/1.1 upstream supports upgrades. Browser reconnects use the existing backoff, resubscription and REST reconciliation. Redis Channels shares events across instances without session-affinity requirements. Connections consume concurrency and active compute on both services and may disconnect on timeout, deploy or scale events. Cloud Run startup uses TCP probes; use authenticated `/health/live/` and `/health/ready/` to check service and dependency health. PostgreSQL failure produces 503 readiness; Redis failure produces a degraded readiness response and stops provider calls. Close idle demo tabs. See [Cloud Run WebSockets](https://docs.cloud.google.com/run/docs/triggering/websockets).

Cloud SQL uses zonal Enterprise `db-f1-micro`, 10 GiB SSD, one retained daily backup, and deletion protection. Its externally addressed connector path requires the Cloud SQL Auth Proxy, IAM and database authentication. Leave authorized networks empty. The application talks to the mounted Unix socket. The lab has no HA SLA. Connect timeout and statement limits bound failures, and short-lived connections keep pressure on shared-core PostgreSQL low. See [Cloud SQL from Cloud Run](https://docs.cloud.google.com/sql/docs/postgres/connect-run).

Memorystore is Basic 1 GiB with AUTH and server TLS on a dedicated VPC. Backend and refresh use a `/26` subnet with Direct VPC egress for private ranges. Internet-bound provider requests retain standard Cloud Run egress. The design needs no connector VMs, Cloud NAT, external load balancer or public Redis port. Pin the Redis instance CA and use `noeviction` to protect accounting keys. Basic Redis can lose ephemeral state during a reset; pause external calls and reconcile counters after a reset before resuming. See [Memorystore TLS](https://docs.cloud.google.com/memorystore/docs/redis/manage-in-transit-encryption) and [Cloud Run networking](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc).

Cloud Scheduler uses OAuth and can execute only the refresh Job. The Job uses a 240-second Redis batch lock, one task, zero retries, a 180-second process timeout, a 100-second work window and up to eight deduplicated cities per batch. It reuses production per-city locks, provider quotas, PostgreSQL idempotency and transaction-commit events. The cloud cron runs every 30 minutes and uses active leases by default. Manual refresh observes the 600-second per-city floor. Local Compose keeps Celery and Beat.

## Environment and IAM

| Identity | Grants |
| --- | --- |
| `atmos7-web` | Backend service invoker, assessment credential secret only |
| `atmos7-api` | Cloud SQL Client in the assessment project, Django, PostgreSQL, Redis URL/CA and Groq secrets; OpenWeather mounted at cutover |
| `atmos7-migrate` | Cloud SQL Client and Django/PostgreSQL secret access; no provider credential or VPC attachment |
| `atmos7-refresh` | Cloud SQL Client plus Django, PostgreSQL, Redis URL/CA and OpenWeather secrets; no Groq credential |
| `atmos7-scheduler` | Refresh Job invoker only; Google-managed Scheduler service agent retains its default service-agent role |

The deployer needs permission to enable APIs, configure the dedicated VPC, create the listed resources and IAM bindings, act as the five service accounts, push images, execute jobs, connect to Cloud SQL and add secret versions. These are temporary operator permissions. Use user or federated credentials for the operator, with no downloaded service-account keys. Confirm the project has billing already enabled with the user's approval and sufficient quotas for zonal Cloud SQL, Memorystore and Cloud Run Direct VPC egress.

| Cloud environment | Value or source |
| --- | --- |
| `ATMOS_ENV`, `ATMOS_CLOUD_RUN`, `DJANGO_DEBUG` | `production`, `true`, `false` |
| `DJANGO_ALLOWED_HOSTS` | API service hostname |
| `DJANGO_CSRF_TRUSTED_ORIGINS`, `WEBSOCKET_ALLOWED_ORIGINS` | Exact frontend HTTPS URL |
| `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER` | `/cloudsql/PROJECT:us-central1:atmos7-pg`, `atmos`, `atmos_app` |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `GROQ_API_KEY`, `OPENWEATHER_API_KEY` | Version-pinned secrets. The OpenWeather key is attached during cutover |
| `REDIS_URL` and `/secrets/redis/ca.pem` | Version-pinned secret URL and per-instance CA bundle |
| `ATMOS_BACKEND_URL`, `ATMOS_ASSESSMENT_ACCESS` | API service HTTPS URL, plus gateway credential secret |
| `WEATHER_PROVIDER`, `LLM_MODEL` | `openweather`, `groq/openai/gpt-oss-120b` |
| `WEATHER_SCHEDULED_REFRESH_ENABLED`, `OPENWEATHER_PERMANENT_CITY_IDS` | Enabled for the Job only. Permanent city IDs are omitted for the temporary deployment. |
| `OPENWEATHER_REQUEST_BUDGET_PER_MINUTE`, `OPENWEATHER_REQUEST_BUDGET_PER_MONTH` | 30, and 10,000 minus already consumed local attempts in that UTC month |

## Phase 7.2 deployment record

Provisioning was authorized and completed. Do not use the following historical pre-deployment sequence as evidence of current resource state; use the [Phase 7.2 verification record](phase-7.2.md) for actual deployed configuration and status.

1. Select the approved dedicated project and its existing authorized billing account. Use the budget amount, thresholds, and retirement date recorded in [Phase 7.2](phase-7.2.md). Budget alerts report spending asynchronously.
2. Install current `gcloud`, Docker, `uv`, PostgreSQL client tools and the Cloud SQL Auth Proxy on the operator workstation. Add these tools to the active PowerShell PATH and sign in using authorized operator access. From the repo root, define the explicitly approved project and create the resources:

   ```powershell
   $project = '<approved-project-id>'
   $approval = @{ Project = $project; ApprovedProject = $project; Apply = $true; BudgetAlertVerified = $true }
   .\infra\cloud\deploy.ps1 -Phase foundation @approval
   ```

   A partial foundation run stops at the failed operation. Inspect the resources already created before resuming specific commands. The script targets exact `atmos7-*` names and does not enable billing.
3. Set the Cloud SQL bootstrap user's password interactively with `gcloud sql users set-password postgres --instance=atmos7-pg --prompt-for-password --project=$project`. Start the Cloud SQL Auth Proxy on the operator machine bound to `127.0.0.1:55432`; the operator needs Cloud SQL Client and local ADC. Use its PostgreSQL client to connect to database `atmos` as `postgres` with an interactive password. Create the app role:

   ```powershell
   cloud-sql-proxy --address 127.0.0.1 --port 55432 "${project}:us-central1:atmos7-pg"
   # In another terminal
   psql --host 127.0.0.1 --port 55432 --dbname atmos --username postgres --password
   ```

   ```sql
   CREATE ROLE atmos_app LOGIN CONNECTION LIMIT 20;
   \password atmos_app
   GRANT CONNECT ON DATABASE atmos TO atmos_app;
   GRANT USAGE, CREATE ON SCHEMA public TO atmos_app;
   ```

   Populate version 1 of the seven secret containers created by `foundation`. Use the Secret Manager console or `gcloud secrets versions add NAME --data-file=PROTECTED_FILE --project=$project`. Keep such files outside the repository, restrict access, avoid trailing newlines in password/key files, and clear the files after use. Values:

   - `atmos7-django`: a fresh random Django signing secret.
   - `atmos7-postgres`: the same password entered for `atmos_app`.
   - `atmos7-groq`: the approved Groq project key.
   - `atmos7-openweather`: the approved rotated Free key.
   - `atmos7-assessment`: UTF-8 JSON `{"username":"<reviewer>","password":"<strong random password of at least 16 characters>"}`.
   - `atmos7-redis-ca`: the PEM chain from the Redis instance's server CA certificates, including all active certificates.
   - `atmos7-redis-url`: `rediss://:<URL-escaped Redis AUTH>@<private-IP>:<TLS-port>/0?ssl_ca_certs=/secrets/redis/ca.pem&ssl_cert_reqs=required&ssl_check_hostname=false`. Obtain the IP and TLS port from the instance. Retrieve AUTH with `gcloud redis instances get-auth-string` in a private operator session without echoing the value to shared logs. Certificate verification uses the dedicated instance CA. The private IP need not be a certificate DNS name.

   Only the gateway receives the reviewer credential. Provider keys stay in the backend/job environment. If using another secret version, pass `-SecretVersion` consistently to release and activation. The certificate mount is a file, so preserve its path in the Redis URL.
4. Build and push immutable images to regional Artifact Registry and deploy by digest. The one-off migration Job runs before the private services. Use a fresh release tag for a subsequent revision.

   ```powershell
   .\infra\cloud\deploy.ps1 -Phase release @approval -ReleaseTag assessment-v1
   ```

5. Confirm local Docker Compose is still healthy. For exclusive provider cutover, set local `WEATHER_SCHEDULED_REFRESH_ENABLED=false` and remove the OpenWeather credential from the runtime configuration used by local backend and Celery. Store its protected backup separately. Recreate the three local application services, drain in-flight tasks, and check the effective settings without printing the key. Leave PostgreSQL and Redis volumes in place. Export a weather-only snapshot and record the local OpenWeather UTC month Redis counter **after** all local outbound calls have stopped. Allow one full minute to elapse before the cloud smoke. Use same-UTC-month counts and carry forward the total when resuming after a Redis reset or environment switch. The local budget cannot include unrelated users of the same OpenWeather account.

   ```powershell
   $snapshotDir = '<existing-private-snapshot-directory>'
   docker compose run --build --rm --no-deps -v "${snapshotDir}:/snapshot" backend python manage.py weather_snapshot export /snapshot/weather.json
   Get-FileHash "$snapshotDir/weather.json" -Algorithm SHA256
   ```

   Keep a protected snapshot copy and verify its SHA-256. The command exports the canonical catalog and persisted `openweather`/`demo` observations at a consistent point in time. It excludes evaluation cities, evaluation observations, and conversation tables. From a local locked backend environment configured for the Cloud SQL proxy (host `127.0.0.1`, port `55432`, database `atmos`, user `atmos_app`, password securely supplied to `POSTGRES_PASSWORD`), run:

   ```powershell
   # Run from backend with the locked Python 3.12 environment.
   uv run --locked python manage.py showmigrations --plan
   uv run --locked python manage.py weather_snapshot import '<private-snapshot-path>'
   uv run --locked python manage.py weather_snapshot export '<new-roundtrip-path>'
   ```

   Compare exact row counts, SHA-256, canonical UUIDs and provider breakdown. Import is atomic and refuses a database with existing weather rows or a non-seed catalog. It reconciles migration-generated seed UUIDs and updates the observation sequence. Preserve the original source until cloud verification and teardown. Verify the Cloud SQL backup setting and at least one completed backup or protected export as appropriate. Use a larger statement timeout only in the isolated restore process if needed.
6. Attach the OpenWeather key and run one private Job execution. Supply the verified previous monthly count. The Job defaults to active leases and should exit promptly without work while the gateway is private and there are no active leases. After publication, verify one eligible refresh using a short-lived lease.

   ```powershell
   .\infra\cloud\deploy.ps1 -Phase activate @approval -LocalCollectionStopped -SnapshotVerified -CarriedAttempts <count>
   ```

7. Verify private backend IAM and frontend with an operator Cloud Run identity upstream of the Basic gate. Use a scoped operator token via `X-Serverless-Authorization` at this stage and the Basic credential in `Authorization`; keep both out of command logs and screenshots. Verify authenticated readiness and unauthorized outside access. When the operator has checked persistence and healthy Redis, publish transport access to the gateway and create the authenticated schedule:

   ```powershell
   .\infra\cloud\deploy.ps1 -Phase publish @approval -LocalCollectionStopped -PrivateChecksVerified
   ```

   Check the public URL in a clean browser: initial Basic challenge, correct login, invalid credentials rejected on routes and WSS, and unauthenticated direct API denied by IAM. Exercise REST/dashboard, CSV, conversation persistence, and actual Groq tool execution. Confirm an authenticated Scheduler dispatch, new OpenWeather PostgreSQL row, matching WebSocket event, and recovery after deliberately closing a socket. Check that the exact trusted origin works and an unrelated origin fails. Confirm Cloud Run request-timeout reconnection, Redis-based cross-instance event delivery under bounded load, controlled DB/Redis failure behavior in an approved test window, and absence of leaked credentials. Verify billing and provider counters after smoke. No live provider or cloud-path result is inferred from local tests.

Use Cloud Logging for the API and refresh Job. Inspect refresh job status and Django structured events for provider failures, lock contention, fallbacks, and created observations. Use the metadata and HTTP status fields in request logs. Keep access credentials, Authorization values, and provider payloads out of diagnostic commands and shared logs. Example operations:

```powershell
gcloud run jobs executions list --job=atmos7-refresh --region=us-central1 --project=$project
gcloud run services logs read atmos7-api --region=us-central1 --project=$project --limit=30
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="atmos7-refresh"' --project=$project --limit=30
```

## Interrupt, rollback, and teardown

Pause Scheduler first when investigating. For budget exhaustion, an overlapping environment, or lost Redis counters, remove the OpenWeather secret from both API and refresh Job deployments and stop pending Job executions. Reconcile the UTC-month allowance before restoring it. Wait for previous revisions and manual calls to drain before enabling local collection again. Deploy previous immutable digests when rolling back code and check schema compatibility first.

Export and verify a final protected weather snapshot before resource deletion. Pause Scheduler and wait for any in-flight Job. Use the guarded teardown script only with explicit deletion approval:

```powershell
.\infra\cloud\teardown.ps1 -Project $project -ApprovedProject $project -Apply -BackupVerified
```

It removes Scheduler, both services, both Jobs, Memorystore, Cloud SQL, Artifact Registry, the seven secrets, runtime IAM bindings, identities, subnet, and network. The managed IP allocation may take time to release; rerun after Direct VPC interfaces or Redis peering are gone. Verify no retained SQL backups, retained images, orphaned networking or active executions remain. Check the billing report after its normal delay and retire the project-scoped budget alert when charges have stopped. A dedicated project can then be removed separately with owner approval. Preserve local Docker volumes and encrypted off-cloud backups.
