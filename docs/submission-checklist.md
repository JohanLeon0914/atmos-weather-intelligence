# ATMOS final submission checklist

## Submission details

- Public GitHub repository: **replace with the published repository URL**. The configured origin URL is not confirmation that the repository is public.
- YouTube demonstration video: [ATMOS technical demonstration](https://www.youtube.com/watch?v=fvb8MoXJh_0). The candidate recorded the demo locally and covered the cloud design; another recording is not required.
- Verified assessment application: <https://atmos7-web-5xm2gbi7sa-uc.a.run.app>
- Evaluator access: obtain the enabled Basic Authentication credential through the candidate and share it over a private channel. Do not add it to this file, the README, a commit, video, issue, or chat visible to evaluators.
- Availability: through December 2, 2026, inclusive, Colombia time. Confirm any extension with the candidate before the scheduled retirement.
- Local fallback: follow [README local instructions](../README.md#run-locally). The local Docker Compose stack remains available after the temporary cloud environment is retired.

## Final technical evidence

- Backend regression: 140 tests passed; approximately 90% combined coverage for weather and agents in the recorded Phase 7.1 scope.
- Frontend: 22 unit/component tests passed.
- Agent evaluation: deterministic 20/20 on the scripted gateway and isolated fixtures; historical live Groq result 11/20. These scores measure different things and remain unchanged.
- Gateway Go tests and documented bounded production smoke checks passed. Browser checks covered dashboard data, charts, pagination/export, WebSocket reconnect and REST reconciliation.
- Data migration: 12 canonical cities and 2,605 observations. An independent local weather-only export matched the Cloud SQL round-trip export.
- Limitations to state: model tool arguments and temporal interpretation can vary; no-data abstention is implemented but not guaranteed by the model; WebSocket events are best effort; Cloud Run can cold-start; Cloud SQL and Redis continue charging while idle; the temporary database and Redis configuration do not provide a high-availability SLA.
- Development duration: no reliable time total is recorded. Do not add an estimated number.

## Security review and publication scope

The final local review covered tracked and untracked files, .env.example, local .env, Compose and deployment configuration, documentation, test fixtures, screenshots, presentation exports, local deployment logs, the weather-only export, built frontend output where present, and all reachable Git history. The scan ran locally; no repository contents were uploaded to an external scanner. No dedicated secret-scanning executable was installed, so a local pattern-based scan was used.

The only high-confidence live-provider credential matches were in ignored local .env. .gitignore excludes .env and .env.* while allowing the safe .env.example; .env is ignored and is not tracked. Pattern review found no provider-key, service-account/private-key, bearer-token, or authentication-credential match in reachable Git history. The GitHub Actions credential-shaped value is a CI-only placeholder. The screenshots were visually reviewed; they show synthetic evidence as labelled and contain no visible credentials or private conversation records.

Files currently intended for publication:

- Root README.md.
- Approved application fixes already present in the worktree: backend/agents/, backend/tests/, and frontend/cloud/.
- Cloud deployment documentation and scripts: infra/cloud/README.md, infra/cloud/costs.md, infra/cloud/deploy.ps1, and infra/cloud/phase-7.2.md.
- docs/development-log.md, docs/presentation/, evaluations/README.md, and this checklist.

Keep excluded:

- .env, all real provider credentials, and any local cloud credentials.
- tmp/, including the local Docker auth config/token seed, database exports, private logs, migration material, and scratch verification scripts.
- Local Python/Node environments, dependency caches, runtime databases, and build/test output.
- The assessment PDF named in .gitignore.
- Unreviewed evaluator credentials and any private conversation or production dump.

Before staging, review the exact allowlist and confirm no new local files were added. .gitignore does not remove files from history; this review found no matching credentials in reachable commits. History rewriting is not part of this submission preparation.

## Git publication preparation

- Current branch at review: master.
- Configured remote name: origin. The repository URL is https://github.com/JohanLeon0914/atmos-weather-intelligence.git; its public visibility and default branch have not been verified.
- Proposed commit message: chore: prepare ATMOS technical assessment submission
- No commit, push, repository creation, or visibility change has been made.

After explicit owner approval, verify and review the allowlisted staged changes before committing:

~~~powershell
git status --short
git remote -v
git add README.md docs/development-log.md docs/submission-checklist.md docs/presentation evaluations/README.md infra/cloud/README.md infra/cloud/costs.md infra/cloud/deploy.ps1 infra/cloud/phase-7.2.md backend/agents/schemas.py backend/agents/services.py backend/agents/tools.py backend/tests/test_agent_service.py backend/tests/test_agent_tools.py frontend/cloud/main.go frontend/cloud/main_test.go
git diff --cached --check
git diff --cached --stat
git diff --cached
git commit -m "chore: prepare ATMOS technical assessment submission"
git push -u origin master
~~~

Before publication, confirm that origin is the intended assessment repository and that master is the intended publication branch. In GitHub repository settings, set visibility to Public only when the owner approves, review repository access and branch protection, and enable secret scanning and push protection when available for the account. Changing a repository to public exposes its code and activity, so confirm the setting before sharing the URL ([visibility settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility), [push protection](https://docs.github.com/en/code-security/how-tos/secure-your-secrets/prevent-future-leaks/enable-push-protection)). Do not place credentials in GitHub variables intended for browser code; configure runtime secrets only through the documented Secret Manager integration.

## Release-day checklist

- [ ] Replace the repository URL placeholder after approved publication.
- [x] Add the already-recorded YouTube video URL.
- [ ] Share evaluator credentials privately and test access with the evaluator.
- [ ] Review project-scoped Billing; alerts are notifications, not a spending cap.
- [ ] Verify the deployment deadline and coordinate any extension before retirement.
- [ ] Confirm that README test scores and limitations match this checklist.
- [ ] Keep the local Compose project and weather database intact.
- [ ] Request separate confirmation before committing or pushing. Do not perform teardown as part of submission.
