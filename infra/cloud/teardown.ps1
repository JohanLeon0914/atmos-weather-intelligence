param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{4,28}[a-z0-9]$')][string]$Project,
    [string]$ApprovedProject,
    [switch]$Apply,
    [switch]$BackupVerified
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $Apply -or $ApprovedProject -ne $Project -or -not $BackupVerified) {
    throw 'Teardown requires explicit authorization, the exact project ID, and a verified backup.'
}
$region = '--region=us-central1'
$location = '--location=us-central1'
$quiet = '--quiet'

function G {
    & gcloud "--project=$Project" @args
    if ($LASTEXITCODE -ne 0) { throw "Teardown stopped at $($args[0..1] -join ' ')." }
}

$schedules = @(G scheduler jobs list $location '--format=value(name)')
if ($schedules -match '(^|/)atmos7-weather-schedule$') {
    G scheduler jobs delete atmos7-weather-schedule $location $quiet
}
$services = @(G run services list $region '--format=value(metadata.name)')
foreach ($name in @('atmos7-web','atmos7-api')) {
    if ($name -in $services) { G run services delete $name $region $quiet }
}
$jobs = @(G run jobs list $region '--format=value(metadata.name)')
foreach ($name in @('atmos7-refresh','atmos7-migrate')) {
    if ($name -in $jobs) { G run jobs delete $name $region $quiet }
}
$redis = @(G redis instances list $region '--format=value(name)')
if ($redis -match '(^|/)atmos7-redis$') { G redis instances delete atmos7-redis $region $quiet }
$sql = @(G sql instances list '--format=value(name)')
if ('atmos7-pg' -in $sql) {
    G sql instances patch atmos7-pg '--no-deletion-protection' '--no-retain-backups-on-delete' '--no-final-backup' $quiet
    G sql instances delete atmos7-pg $quiet
}
$repos = @(G artifacts repositories list $location '--format=value(name)')
if ($repos -match '(^|/)atmos7-images$') {
    G artifacts repositories delete atmos7-images $location $quiet
}
$secrets = @(G secrets list '--format=value(name)')
foreach ($name in @('django','postgres','assessment','groq','redis-url','redis-ca','openweather')) {
    if ($secrets -match "(^|/)atmos7-$name$") { G secrets delete "atmos7-$name" $quiet }
}
$accounts = @(G iam service-accounts list '--format=value(email)')
foreach ($name in @('atmos7-api','atmos7-web','atmos7-migrate','atmos7-refresh','atmos7-scheduler')) {
    $account = "$name@$Project.iam.gserviceaccount.com"
    if ($account -notin $accounts) { continue }
    if ($name -in @('atmos7-api','atmos7-migrate','atmos7-refresh')) {
        G projects remove-iam-policy-binding $Project "--member=serviceAccount:$account" '--role=roles/cloudsql.client' '--condition=None' $quiet | Out-Null
    }
    G iam service-accounts delete $account $quiet
}
$subnets = @(G compute networks subnets list '--filter=region:us-central1' '--format=value(name)')
if ('atmos7-run' -in $subnets) { G compute networks subnets delete atmos7-run $region $quiet }
$networks = @(G compute networks list '--format=value(name)')
if ('atmos7-net' -in $networks) { G compute networks delete atmos7-net $quiet }
Write-Output 'Check for retained SQL backups and confirm charges have stopped before removing the budget alert.'
