# Phase 7.2 assessment environment

Project `atmos-516214`, region `us-central1`. Activation planned for November 29, 2026. Manual retirement is December 2, 2026, at 23:59 America/Bogota (December 3 at 04:59 UTC).

## Pre-provision estimate

November 29 list prices in USD. The 84-hour window is rounded up from the remaining deployment window at preflight. No discounts, billing credits, or Google Free Tier consumption are assumed. Figures are before tax and exchange-rate differences.

| Category | Basis | Zero visitors | Light evaluator traffic |
| --- | --- | ---: | ---: |
| Cloud SQL compute | Enterprise `db-f1-micro`, zonal, 84 h × $0.0105 | $0.88 | $0.88 |
| Memorystore compute | Basic 1 GiB × 84 h × $0.049/GiB-h | $4.12 | $4.12 |
| SQL storage and backups | Fixed 10 GiB SSD at $0.000232877/GiB-h, plus 1 GiB of used backup capacity at $0.000109589/GiB-h | $0.20 | $0.20 |
| Cloud Run services | Request-billed, minimum 0, maximum 2 each. Light scenario includes 3 active hours for one gateway/backend pair, with open WebSocket time included and up to 5,000 billable requests | $0.00 | $0.56 |
| Scheduled executions | One Scheduler job prorated at $0.10/job-month. Up to 168 refresh ticks and three one-off executions, billed for 60 s each with 1 vCPU and 512 MiB | $0.21 | $0.21 |
| Builds and registry | Two local builds, one immutable image per service, up to 2 GiB at $0.10/GiB-month | $0.02 | $0.02 |
| Secret Manager | Seven live versions, one per secret, plus an access allowance | $0.06 | $0.06 |
| Networking | No NAT, load balancer, or connector VM. Egress allowance at $0.19/GiB for 0.5/1 GiB respectively | $0.10 | $0.19 |
| Logging | Up to 0.10/0.15 GiB at $0.50/GiB, default retention | $0.05 | $0.08 |
| External providers | Groq and OpenWeather free plans within account quotas | $0.00 | $0.00 |
| **Through December 2** | **Rounded after summing unrounded inputs** | **$5.64** | **$6.32** |

Minimum continuously billed database, SSD, and Redis cost is **$0.0618/hour**, or **$1.48 per day**. The illustrated backup raises that to about **$0.0619/hour**. Registry, secret versions, and scheduled ticks add a small ongoing cost. Zero visitors include the empty scheduled Jobs and preflight/smoke allowances. Light traffic averages roughly **$1.81 per 24 hours** over this model window. A hypothetical 19% tax on the modeled subtotal would put light traffic at roughly $7.52. The account's actual charges depend on tax, exchange rate, SKU and usage.

Cap traffic with existing concurrency and instance settings. One gateway/backend pair held active by WebSockets costs about $0.186/hour at list price. More simultaneous instances, long-lived sockets, job duration beyond the minimum, logs, egress, retained images, backups, or delayed retirement increase spend. Billing can be delayed. Use the project-filtered Cloud Billing report and manually review at the USD 10 equivalent. The budget alert does not interrupt service.

Official rates and behavior: [Cloud SQL](https://cloud.google.com/sql/pricing), [Memorystore for Redis](https://cloud.google.com/memorystore/docs/redis/pricing?authuser=2), [Cloud Run](https://cloud.google.com/run/pricing), [Cloud Scheduler](https://cloud.google.com/scheduler/pricing), [Artifact Registry](https://cloud.google.com/artifact-registry/pricing), [Secret Manager](https://cloud.google.com/secret-manager/pricing), [Cloud Logging](https://cloud.google.com/products/observability/pricing), [VPC pricing](https://cloud.google.com/vpc/network-pricing), and [billing budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets).

## Runtime choices

- Request-based Cloud Run services scale to zero. Browser reconnect and REST reconciliation handle a closed socket or a new instance. Open WebSockets keep instances active.
- Cloud SQL remains on until retirement. Use fixed 10 GiB SSD, one retained automatic backup, zonal shared core, connector enforcement, and the independently protected local export as the main recovery copy. Verify PITR is off and no backups are retained on deletion.
- Basic Redis remains on. Direct VPC egress is limited to private ranges. Redis uses TLS, AUTH, and no eviction. The Cloud SQL Auth Proxy and IAM authenticate the separate SQL path.
- A 30-minute Scheduler tick runs one bounded refresh Job. The Job checks short-lived browser leases, exits promptly without eligible work, and retains the batch and per-city locks. Permanent monitoring is disabled for the assessment. An evaluator can trigger the existing bounded manual refresh and see the periodic automatic update while keeping the dashboard open.
- Provider credentials are version-pinned in Secret Manager. Model calls use the existing Groq model and limits. The weather cutover disables local outbound collection and carries forward the current UTC-month count.

## Access and local fallback

The owner can open [the evaluator access secret](https://console.cloud.google.com/security/secret-manager/secret/atmos7-assessment/versions?project=atmos-516214), select the enabled version used by the gateway, and reveal it in a private console session. Send the HTTPS URL and the login details through an approved private channel. Keep the password out of the video, browser screenshots, terminal output and repository. The Django service uses IAM and is reached through the authenticated gateway.

The weather-only export is outside the tracked tree at `tmp/phase72-private/weather.json`. It contains 12 cities and 2,605 observations (491 OpenWeather, 2,114 synthetic demo). Its SHA-256 is `a28b07bbe28805c1735c9e2c8720ab52bf0414430d678344ac8cce68721cfa75`. The source database remains on its original Docker volume. For the local fallback during cutover, keep the provider-off Compose override when recreating services:

```powershell
docker compose -f docker-compose.yml -f tmp/phase72-private/local-no-weather-egress.yml up -d
```

## Phase 8.2 submission update

The candidate confirmed that the assessment video was recorded using local Docker Compose and already covers the Google Cloud architecture. No additional recording is required for submission. The repository README and submission checklist carry the public assessment URL, authentication reminder, December 2 availability deadline, local run instructions, and known limitations. The live Groq evaluation score remains the historical 11/20; the deployment's two bounded smoke-test turns are documented separately and do not alter that score.

The override leaves the local catalog, historical reads, and Groq configuration usable. It prevents scheduled and request-driven OpenWeather calls. Before restoring local weather collection, verify cloud collection is stopped, preserve the latest UTC-month allowance, and reconcile the provider counter. Avoid recomposing with the original provider credential during the cloud assessment window.

The Cloud Run migration Job completed successfully. The weather-only import into Cloud SQL and its independent re-export matched the local export byte for byte. PostgreSQL read-only queries on both databases returned Bogotá 17.86 °C (11 rows) and Bucaramanga 26.69 °C (10 rows) for November 26–27, 2026 at 00:00 UTC. The derived difference is −8.83 °C. Cali had zero OpenWeather rows for January 1–2, 2026 at 00:00 UTC. See [the exact demo questions](../../docs/presentation/demo-checklist.md).

## Deployment changes

The deployment script explicitly selects request-based CPU allocation, keeps the two-instance ceiling, retains one daily SQL backup, and permits refresh from active leases with no permanent city IDs. The original SQL and Redis sizes remain unchanged.

Private verification initially found a 502 in the gateway. The cloned Go HTTP transport advertised HTTP/2 during TLS negotiation while its client wrote HTTP/1.1. A TLS-backed local regression test reproduced the malformed response from the previous transport. The corrected gateway advertises HTTP/1.1 explicitly, verifies TLS certificates, replaces incoming authorization with the gateway's IAM ID token, and logs fixed error categories. The corrected private release passed the TLS regression, the gateway auth/Upgrade test, unauthenticated direct Django rejection, and protected HTTP liveness and readiness.

## Production verification

The evaluator uses the [public HTTPS gateway](https://atmos7-web-5xm2gbi7sa-uc.a.run.app). Basic Authentication protects the frontend, REST and WSS. The Django endpoint requires IAM. The public gateway returned 401 without valid credentials, while direct unauthenticated Django returned 403. The gateway rejected an unrelated Origin for WSS and a monitoring POST. Authenticated liveness and readiness returned 200, with both PostgreSQL and Redis healthy.

| Provisioned resource | Verified configuration |
| --- | --- |
| `atmos7-web`, `atmos7-api` | Cloud Run in `us-central1`, request-based CPU, no startup CPU boost, minimum 0 and maximum 2 per service. Gateway 1 vCPU/512 MiB, concurrency 12. Django 1 vCPU/1 GiB, concurrency 8. Both use a 900-second timeout. |
| `atmos7-pg` | PostgreSQL 16 Enterprise `db-f1-micro`, zone `us-central1-c`, always on, fixed 10 GiB SSD, one retained daily backup. Connector enforcement and deletion protection enabled. The TCP address has no authorized networks and Cloud Run uses the mounted Unix socket. |
| `atmos7-redis`, `atmos7-net`, `atmos7-run` | Basic Redis 7.2, 1 GiB, AUTH and server TLS, private peering and `noeviction`. Django and the weather Job use Direct VPC egress for private ranges through the dedicated subnet. |
| `atmos7-migrate`, `atmos7-refresh`, `atmos7-weather-schedule` | Migration Job completed. Refresh uses one task and zero retries. Scheduler runs every 30 minutes with OAuth and the dedicated Job invoker. No permanent monitoring city IDs are set. |
| `atmos7-images`, Secret Manager, Cloud Logging | Immutable deployment by digest, seven version-pinned secrets, five dedicated service accounts, and standard Cloud Logging. Superseded gateway manifests share the existing layers and are covered by repository teardown. |

- The initial refresh Job completed with zero eligible work. The first test invocation through Scheduler produced a successful execution. A bounded refresh test delivered OpenWeather observation **2641** over public WSS, and a fresh REST request after resubscribing returned the same ID. This verifies the shared Redis channel layer between a Cloud Run Job and the Django service.
- Chromium loaded and compared Bogotá and Bucaramanga, rendered historical charts and the table, connected over WSS, and reconciled with REST after a controlled client-side disconnect. The live API returned page 2 with three OpenWeather rows from a total of 11, and CSV export contained 11 rows.
- Two real Groq turns verified typed tools, OpenWeather evidence, the −8.83 °C comparison, and abstention for Cali. A fresh GET with the same session returned both stored turns. The complete evaluation dataset was not rerun.
- All files in the deployed frontend image and 160 Cloud Logging entries sampled during verification were checked for the configured secret values. The values were absent in both checks.
- The local numerator of 471 November OpenWeather attempts was carried into cloud as a remaining maximum of 9,529 attempts per UTC month, with 30 per minute and a minimum refresh interval of 600 seconds per city. The effective December ceiling stays below the approved maximum.

### Scale-to-zero and scheduled execution addendum — November 29, 2026

After more than 30 minutes without application requests, Cloud Monitoring returned no `container/instance_count` time series for either the gateway or Django revision during the preceding 30-minute interval. One authenticated readiness request then returned HTTP 200 with healthy dependencies in 13.36 seconds. Cloud Run system logs recorded `Starting new instance` for the gateway at 22:21:33 UTC and the backend at 22:21:34 UTC, followed by successful startup probes. This confirms a post-idle autoscaling start. The first attempt to require explicit zero-valued active and idle metric samples was inconclusive because no time series were emitted; absence of a series is recorded as absence of metric data, not as an observed zero sample. Service configuration independently confirms minimum instances 0 and request-based CPU billing.

The scheduled refresh configuration remained enabled at 30-minute intervals. Cloud Scheduler's 22:00 UTC attempt succeeded, and its Cloud Run Job execution completed with one successful task and no failed tasks. The Job exited normally with no permanent city list configured. No uptime checks or keep-alive traffic were used.

## Billing and retirement

The project-scoped budget is **COP 52,477**, approximately USD 15 at the November 29 Superintendencia Financiera TRM of 3,498.46 COP/USD. It excludes credits and uses actual spend alerts at 50%, 67%, 80%, and 100%. The custom period spans both billing months (November 29 through December 3 UTC), so the alert tracks the complete assessment rather than resetting December 1. Use [Cloud Billing reports](https://console.cloud.google.com/billing) with the project and custom date filters to review cumulative actuals, late-arriving charges, credits and taxes. The owner should review near **COP 34,985** (approximately USD 10), allowing for Google's billing conversion and reporting delay. [Official TRM data](https://www.datos.gov.co/Econom-a-y-Finanzas/Tasa-de-Cambio-Representativa-del-Mercado-Historic/mcec-87by/data_preview).

At retirement, verify the exact project, export the final weather-only snapshot through the Cloud SQL proxy, hash it, and record the last weather-provider monthly counter if local collection will resume in the same UTC month. Stop new Scheduler dispatch and wait for any active refresh Job to end before deleting. The following inventory is read-only and reports resource identifiers without environment variables or secret values.

```powershell
$project = 'atmos-516214'
gcloud projects describe $project --project=$project --format='value(projectId)'
gcloud run services list --region=us-central1 --project=$project --format='value(metadata.name)'
gcloud run jobs list --region=us-central1 --project=$project --format='value(metadata.name)'
gcloud scheduler jobs list --location=us-central1 --project=$project --format='value(name)'
gcloud sql instances list --project=$project --format='value(name)'
gcloud sql backups list --instance=atmos7-pg --project=$project --format='value(id,status)'
gcloud redis instances list --region=us-central1 --project=$project --format='value(name)'
gcloud artifacts repositories list --location=us-central1 --project=$project --format='value(name)'
gcloud secrets list --project=$project --format='value(name)'
gcloud compute networks subnets list --project=$project --filter='name=atmos7-run' --format='value(name)'
gcloud compute networks list --project=$project --filter='name=atmos7-net' --format='value(name)'
```

With separate deletion approval and a verified recovery copy, run:

```powershell
gcloud scheduler jobs pause atmos7-weather-schedule --location=us-central1 --project=atmos-516214
.\infra\cloud\teardown.ps1 -Project atmos-516214 -ApprovedProject atmos-516214 -Apply -BackupVerified
```

Recheck that all ATMOS resources, retained SQL or final backups, images, secret versions, paid log sinks, and reserved networking are gone. Cloud SQL storage/backups, Redis, registry and enabled secret versions can accrue costs independently of the Cloud Run services. Direct VPC interface and peering cleanup can delay subnet removal. Retain the project budget until billing has settled, then remove the assessment-specific budget if desired. Preserve local Docker volumes and the local snapshot.

## Retirement execution record � December 2, 2026

The owner requested deactivation after the assessment review. The guarded teardown was run against the verified project ID `atmos-516214` with the independent weather export verified. Cloud Run services and Jobs, Cloud Scheduler, Cloud SQL and its backups, Memorystore, Artifact Registry, seven Secret Manager secrets, five ATMOS service accounts, and the ATMOS Cloud SQL IAM binding were removed. The temporary evaluator credential was therefore removed. The local database and Docker data were preserved.

The active `gcloud` default was the unrelated project `nutri-ia-7e1e2`; all retirement commands explicitly targeted `atmos-516214`. No operation targeted the default project. The project itself, its project-scoped billing budget, the Google default service account, and the default VPC were retained.

The teardown reached the dedicated network cleanup and stopped because Google still had a managed `SERVERLESS` address attached to subnet `atmos7-run`. The address cannot be deleted manually; Cloud Run Direct VPC egress documentation gives a 1�2 hour release window after removing Cloud Run resources. The ATMOS subnet and `atmos7-net` therefore remain pending automatic address release and a later guarded teardown retry. No ATMOS application compute, database, Redis, scheduled job, stored image, or secret remains. Review the project billing report after delayed usage has settled; the budget is retained for that review.
