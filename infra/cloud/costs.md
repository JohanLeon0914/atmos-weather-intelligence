# Phase 7.1 cost approval

Historical planning estimate. The approved dates, project budget, and deployed operating record are in [Phase 7.2](phase-7.2.md).

Region: **Iowa, us-central1**. USD list prices, 30-day planning month, before taxes or credits. No billing account or promotional eligibility was verified. Request approval for an expected **about $14 for seven days**, with a **$25 operating envelope** and a mandatory review at $20. The envelope is an operator decision, not a technical spending cap.

| Resource or assumption | USD per hour, averaged | Per day | 30 days | Seven days |
| --- | ---: | ---: | ---: | ---: |
| Cloud SQL shared core, $0.0105/h | 0.01050 | 0.252 | 7.56 | 1.76 |
| Cloud SQL 10 GiB SSD and 5 GiB of billable backups | 0.00288 | 0.069 | 2.07 | 0.48 |
| Memorystore Basic 1 GiB, $0.049/GiB-hour | 0.04900 | 1.176 | 35.28 | 8.23 |
| Artifact Registry 2 GiB and seven Secret Manager versions | 0.00085 | 0.020 | 0.61 | 0.14 |
| Two Cloud Run services, one active instance each for 2 h/day | 0.01553 | 0.373 | 11.18 | 2.61 |
| Refresh Job 48/day, billed minimum 60 s each, 1 vCPU and 512 MiB | 0.00228 | 0.055 | 1.64 | 0.38 |
| One Scheduler job, before any free allowance | 0.00013 | 0.003 | 0.10 | 0.02 |
| Egress, 2 GiB/week at $0.19/GiB budget rate | 0.00226 | 0.054 | 1.63 | 0.38 |
| Logs at 100 MiB/week plus assessment request allowance | 0.00045 | 0.011 | 0.32 | 0.08 |
| **Illustrative total** | **0.084** | **2.01** | **60.40** | **14.08** |

The storage, database compute, Redis, and enabled secret versions accrue costs even with no evaluators connected. Estimated idle floor is about **$0.063/h or $1.52/day** before scheduling and traffic. The one-off small migration and smoke should add only cents under the sizing above. Artifact pulls use the same region and builds run on the operator's machine. The design provisions no NAT gateway, public load balancer, paid VPC connector, or separate VM. Same-region transfers and operator access should be reviewed on the project billing report. The egress allowance covers browser traffic (including a South America destination), provider calls, and a small same-region/networking reserve; actual destination SKUs and volume determine the bill.

Cloud Run compute uses $0.000024/vCPU-second and $0.0000025/GiB-second during active service use, plus $0.40/million requests before free allowances. The Job uses $0.000018/vCPU-second plus $0.000002/GiB-second and a one-minute minimum. Extra open WebSockets can keep each tier billable. One extra active pair costs about $0.186/hour. If both services run continuously at their two-instance settings, compute alone would be about **$8.94/day**, and the stacks would approach **$10.52/day before material egress or logs**. Service instance limits and timeouts are risk controls, not guarantees on invoices. Larger backups, unusually long jobs, network traffic, and additional versions increase charges.

Published Free Tier allotments may cover some Cloud Run CPU/RAM/requests, Cloud Scheduler jobs, Artifact Registry storage, Secret Manager versions/access operations, and Cloud Logging ingestion. They can be shared with other projects and were excluded from the estimate. The Cloud SQL shared core and Memorystore Basic prices were budgeted in full. Groq and OpenWeather use the user-confirmed Free provider plans under their own quotas. No credits, discounts, promotional eligibility, or third-party billing changes are assumed.

## Approval and operating controls

- Use a dedicated, existing project with explicitly approved billing. Set a project-filtered $25 budget alert with 50%, 80%, and 100% actual thresholds and a forecast alert. Alerts can arrive after usage has accrued. At $20 actual or forecast, pause collection, restrict access if necessary, and review before continuing.
- Keep service minimums at zero, cap instances at two per service, keep 15-minute HTTP/WSS timeouts, and use one bounded Job execution per scheduled tick. Use one Redis GiB, fixed 10 GiB SQL SSD and limited backup retention. Avoid retaining old image tags and secret versions after the assessment.
- Schedule teardown after seven days. Delete Scheduler, Cloud Run services and jobs, Memorystore, Cloud SQL and backups, Artifact Registry, secrets and IAM bindings, then the subnet and network. Verify billing after its reporting delay. See the [guarded runbook](README.md).

## Lower-cost alternative

A dedicated Iowa E2-medium VM with 20 GiB standard Persistent Disk and one external IPv4 is roughly **$0.040/hour, $0.95/day, $6.65/seven days, or $28.50/30 days** before backups, DNS, taxes, logs, and outbound traffic. Use TLS and a Basic-auth reverse proxy for all public routes, bind Django, PostgreSQL and Redis privately, and run Compose and one local Celery Beat scheduler. Keep the same persistence, tool calls, export, provider quotas and WebSocket behavior. This option needs a DNS name, OS patching, backup and restore ownership, and a single VM accepting failure risk. It sacrifices managed database/Redis operations, Cloud Run elasticity, and Scheduler IAM integration. The already verified local deployment remains the no-cloud-cost option.

## Official price sources

- [Cloud SQL pricing](https://cloud.google.com/sql/pricing?hl=en) and [Memorystore for Redis pricing](https://cloud.google.com/memorystore/docs/redis/pricing?authuser=2)
- [Cloud Run pricing](https://cloud.google.com/run/pricing) and [Cloud Scheduler pricing](https://cloud.google.com/scheduler/pricing)
- [Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing) and [Secret Manager pricing](https://cloud.google.com/secret-manager/pricing)
- [Google Cloud Observability pricing](https://cloud.google.com/products/observability/pricing) and [VPC network pricing](https://cloud.google.com/vpc/network-pricing)
- [E2 VM pricing](https://cloud.google.com/products/compute/pricing/general-purpose), [Persistent Disk pricing](https://cloud.google.com/products/block-storage), and [Cloud Billing budget behavior](https://cloud.google.com/billing/docs/how-to/budgets)
