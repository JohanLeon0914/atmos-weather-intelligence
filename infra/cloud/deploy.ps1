param(
    [Parameter(Mandatory)][ValidateSet('foundation','release','activate','publish')][string]$Phase,
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{4,28}[a-z0-9]$')][string]$Project,
    [string]$ApprovedProject,
    [switch]$Apply,
    [switch]$BudgetAlertVerified,
    [switch]$LocalCollectionStopped,
    [switch]$SnapshotVerified,
    [switch]$PrivateChecksVerified,
    [ValidateRange(0,9999)][int]$CarriedAttempts = 0,
    [string]$CityIds,
    [ValidatePattern('^[a-z0-9][a-z0-9._-]{0,79}$')][string]$ReleaseTag = 'assessment-v1',
    [ValidateRange(1,9999)][int]$SecretVersion = 1
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $Apply -or $ApprovedProject -ne $Project) {
    throw 'Blocked: Phase 7.2 requires explicit approval and -Apply -ApprovedProject <project-id>.'
}
if (-not $BudgetAlertVerified) { throw 'Configure the approved project budget alerts first.' }

$region = 'us-central1'
$network = 'atmos7-net'
$subnet = 'atmos7-run'
$sql = 'atmos7-pg'
$redis = 'atmos7-redis'
$repo = 'atmos7-images'
$api = 'atmos7-api'
$web = 'atmos7-web'
$migrate = 'atmos7-migrate'
$refresh = 'atmos7-refresh'
$schedule = 'atmos7-weather-schedule'
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent

function G {
    & gcloud "--project=$Project" @args
    if ($LASTEXITCODE -ne 0) { throw "gcloud failed while running $($args[0..1] -join ' ')." }
}
function D {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "docker failed while running $($args[0])." }
}
function Account([string]$Name) { "$Name@$Project.iam.gserviceaccount.com" }
function SecretAccess([string]$Name, [string]$Principal) {
    G secrets add-iam-policy-binding $Name "--member=serviceAccount:$Principal" '--role=roles/secretmanager.secretAccessor' | Out-Null
}
function SecretRef([string]$Name) { "${Name}:$SecretVersion" }

$apiAccount = Account $api
$webAccount = Account $web
$migrationAccount = Account $migrate
$refreshAccount = Account $refresh
$schedulerAccount = Account 'atmos7-scheduler'
$connection = "${Project}:${region}:$sql"
$regional = "--region=$region"
$db = 'POSTGRES_DB=atmos,POSTGRES_USER=atmos_app,POSTGRES_STATEMENT_TIMEOUT_MS=3500,POSTGRES_CONN_MAX_AGE=0'
$baseline = "ATMOS_ENV=production,ATMOS_CLOUD_RUN=true,DJANGO_DEBUG=false,DJANGO_ALLOWED_HOSTS=localhost,DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost,WEBSOCKET_ALLOWED_ORIGINS=https://localhost,POSTGRES_HOST=/cloudsql/$connection,$db,WEATHER_SCHEDULED_REFRESH_ENABLED=false"
$appSecrets = 'DJANGO_SECRET_KEY=' + (SecretRef 'atmos7-django') + ',POSTGRES_PASSWORD=' + (SecretRef 'atmos7-postgres')
$redisSecrets = 'REDIS_URL=' + (SecretRef 'atmos7-redis-url') + ',/secrets/redis/ca.pem=' + (SecretRef 'atmos7-redis-ca')
$vpc = @("--network=$network", "--subnet=$subnet", '--vpc-egress=private-ranges-only')

if ($Phase -eq 'foundation') {
    if ((G billing projects describe $Project '--format=value(billingEnabled)') -ne 'True') {
        throw 'An already authorized, billing-enabled project is required.'
    }
    G services enable run.googleapis.com sqladmin.googleapis.com redis.googleapis.com compute.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com cloudscheduler.googleapis.com iam.googleapis.com
    G artifacts repositories create $repo '--repository-format=docker' "--location=$region" '--immutable-tags'
    G compute networks create $network '--subnet-mode=custom'
    G compute networks subnets create $subnet $regional "--network=$network" '--range=10.71.0.0/26'
    foreach ($name in @($api,$web,$migrate,$refresh,'atmos7-scheduler')) {
        G iam service-accounts create $name
    }
    foreach ($name in @('django','postgres','assessment','groq','redis-url','redis-ca','openweather')) {
        G secrets create "atmos7-$name" '--replication-policy=automatic'
    }
    foreach ($identity in @($apiAccount,$migrationAccount,$refreshAccount)) {
        G projects add-iam-policy-binding $Project "--member=serviceAccount:$identity" '--role=roles/cloudsql.client' '--condition=None' | Out-Null
        SecretAccess 'atmos7-django' $identity
        SecretAccess 'atmos7-postgres' $identity
    }
    SecretAccess 'atmos7-assessment' $webAccount
    SecretAccess 'atmos7-groq' $apiAccount
    foreach ($identity in @($apiAccount,$refreshAccount)) {
        SecretAccess 'atmos7-redis-url' $identity
        SecretAccess 'atmos7-redis-ca' $identity
        SecretAccess 'atmos7-openweather' $identity
    }
    G sql instances create $sql '--database-version=POSTGRES_16' '--edition=ENTERPRISE' '--tier=db-f1-micro' $regional '--availability-type=zonal' '--storage-type=SSD' '--storage-size=10' '--no-storage-auto-increase' '--backup-start-time=04:00' '--retained-backups-count=1' '--no-retain-backups-on-delete' '--no-final-backup' '--deletion-protection' '--assign-ip' '--connector-enforcement=REQUIRED'
    G sql databases create atmos "--instance=$sql"
    G redis instances create $redis $regional '--tier=basic' '--size=1' '--redis-version=redis_7_2' '--connect-mode=DIRECT_PEERING' "--network=$network" '--enable-auth' '--transit-encryption-mode=SERVER_AUTHENTICATION' '--redis-config=maxmemory-policy=noeviction'
    return
}

$registryHost = "$region-docker.pkg.dev"
$registry = "$registryHost/$Project/$repo"
if ($Phase -eq 'release') {
    G auth configure-docker $registryHost '--quiet'
    $apiTag = "$registry/backend:$ReleaseTag"
    $webTag = "$registry/frontend:$ReleaseTag"
    D build '--platform=linux/amd64' -t $apiTag "$root/backend"
    D build '--platform=linux/amd64' -t $webTag -f "$root/frontend/Dockerfile.cloud" "$root/frontend"
    D push $apiTag
    D push $webTag
    $apiDigest = G artifacts docker images describe $apiTag '--format=value(image_summary.digest)'
    $webDigest = G artifacts docker images describe $webTag '--format=value(image_summary.digest)'
    if ($apiDigest -notmatch '^sha256:[a-f0-9]{64}$' -or $webDigest -notmatch '^sha256:[a-f0-9]{64}$') {
        throw 'Could not resolve both immutable image digests.'
    }
    $apiImage = "$registry/backend@$apiDigest"
    $webImage = "$registry/frontend@$webDigest"
    $migrationEnv = $baseline.Replace('POSTGRES_STATEMENT_TIMEOUT_MS=3500','POSTGRES_STATEMENT_TIMEOUT_MS=60000')
    G run jobs deploy $migrate $regional "--image=$apiImage" "--service-account=$migrationAccount" "--set-cloudsql-instances=$connection" "--set-env-vars=$migrationEnv" "--set-secrets=$appSecrets" '--command=python' '--args=manage.py,migrate,--noinput' '--tasks=1' '--parallelism=1' '--max-retries=0' '--task-timeout=300s' '--cpu=1' '--memory=512Mi'
    G run jobs execute $migrate $regional '--wait'
    $apiFlags = @($regional,"--image=$apiImage","--service-account=$apiAccount",'--execution-environment=gen2','--ingress=all','--no-allow-unauthenticated','--invoker-iam-check','--no-use-http2','--port=8000','--cpu=1','--memory=1Gi','--concurrency=8','--min=0','--max=2','--timeout=900s','--cpu-throttling','--no-cpu-boost',"--set-cloudsql-instances=$connection",'--startup-probe=tcpSocket.port=8000,periodSeconds=5,timeoutSeconds=2,failureThreshold=12')
    $apiSecrets = "$appSecrets,$redisSecrets,GROQ_API_KEY=$(SecretRef 'atmos7-groq')"
    $apiEnvironment = "$baseline,WEATHER_PROVIDER=openweather,LLM_MODEL=groq/openai/gpt-oss-120b,AGENT_MAX_RETRIES=0"
    G run deploy $api @apiFlags @vpc "--set-env-vars=$apiEnvironment" "--set-secrets=$apiSecrets"
    $apiUrl = G run services describe $api $regional '--format=value(status.url)'
    G run services add-iam-policy-binding $api $regional "--member=serviceAccount:$webAccount" '--role=roles/run.invoker'
    G run deploy $web $regional "--image=$webImage" "--service-account=$webAccount" '--no-allow-unauthenticated' '--invoker-iam-check' '--no-use-http2' '--ingress=all' '--port=8080' '--cpu=1' '--memory=512Mi' '--concurrency=12' '--min=0' '--max=2' '--timeout=900s' '--cpu-throttling' '--no-cpu-boost' "--set-env-vars=ATMOS_BACKEND_URL=$apiUrl" "--set-secrets=ATMOS_ASSESSMENT_ACCESS=$(SecretRef 'atmos7-assessment')"
    $webUrl = G run services describe $web $regional '--format=value(status.url)'
    if ($webUrl -notmatch '^https://[a-z0-9.-]+\.run\.app$' -or $apiUrl -notmatch '^https://[a-z0-9.-]+\.run\.app$') {
        throw 'Unexpected Cloud Run service URL.'
    }
    $apiHost = ([uri]$apiUrl).Host
    G run services update $api $regional "--update-env-vars=DJANGO_ALLOWED_HOSTS=$apiHost,DJANGO_CSRF_TRUSTED_ORIGINS=$webUrl,WEBSOCKET_ALLOWED_ORIGINS=$webUrl"
    G run jobs deploy $refresh $regional "--image=$apiImage" "--service-account=$refreshAccount" "--set-cloudsql-instances=$connection" @vpc "--set-env-vars=$baseline,WEATHER_PROVIDER=openweather,WEATHER_MAX_RETRIES=0" "--set-secrets=$appSecrets,$redisSecrets" '--command=python' '--args=manage.py,cloud_refresh' '--tasks=1' '--parallelism=1' '--max-retries=0' '--task-timeout=180s' '--cpu=1' '--memory=512Mi'
    Write-Output "Private release ready. Import the weather snapshot before activation. Gateway URL: $webUrl"
    return
}

if ($Phase -eq 'publish') {
    if (-not $PrivateChecksVerified -or -not $LocalCollectionStopped) {
        throw 'Publishing requires successful private service and collection checks and exclusive cloud collection.'
    }
    G run jobs add-iam-policy-binding $refresh $regional "--member=serviceAccount:$schedulerAccount" '--role=roles/run.invoker'
    G scheduler jobs create http $schedule "--location=$region" '--schedule=*/30 * * * *' '--time-zone=Etc/UTC' '--http-method=POST' "--uri=https://run.googleapis.com/v2/projects/$Project/locations/$region/jobs/${refresh}:run" "--oauth-service-account-email=$schedulerAccount" '--oauth-token-scope=https://www.googleapis.com/auth/cloud-platform' '--max-retry-attempts=0' '--attempt-deadline=60s'
    G run services add-iam-policy-binding $web $regional '--member=allUsers' '--role=roles/run.invoker'
    return
}

if (-not $LocalCollectionStopped -or -not $SnapshotVerified -or -not $PSBoundParameters.ContainsKey('CarriedAttempts')) {
    throw 'Activation requires a verified import, disabled local provider traffic, and an explicit current-month counter.'
}
$ids = @()
if ($CityIds) {
    $ids = @($CityIds -split ',' | ForEach-Object { ([guid]$_).ToString() })
    if ($ids.Count -ne 6 -or @($ids | Select-Object -Unique).Count -ne 6) {
        throw 'For optional permanent monitoring, supply six distinct imported canonical UUIDs.'
    }
}
$monthly = 10000 - $CarriedAttempts
$openweather = 'OPENWEATHER_API_KEY=' + (SecretRef 'atmos7-openweather')
$limits = "OPENWEATHER_REQUEST_BUDGET_PER_MINUTE=30,OPENWEATHER_REQUEST_BUDGET_PER_MONTH=$monthly,OPENWEATHER_MIN_REFRESH_INTERVAL_SECONDS=600"
G run services update $api $regional "--update-env-vars=$limits" "--update-secrets=$openweather"
if ($ids.Count) {
    G run jobs update $refresh $regional ("--update-env-vars=^|^WEATHER_SCHEDULED_REFRESH_ENABLED=true|OPENWEATHER_PERMANENT_CITY_IDS=" + ($ids -join ',') + '|' + $limits.Replace(',', '|')) "--update-secrets=$openweather"
} else {
    G run jobs update $refresh $regional "--update-env-vars=WEATHER_SCHEDULED_REFRESH_ENABLED=true,$limits" '--remove-env-vars=OPENWEATHER_PERMANENT_CITY_IDS' "--update-secrets=$openweather"
}
G run jobs execute $refresh $regional '--wait'
Write-Output 'Inspect the private gateway and refresh execution before publishing.'
