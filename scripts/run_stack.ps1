<#
  Start a multi-process stack: several API servers and several calculation workers.

  Every leg is pointed at the same storage, which is the point of the exercise - no
  process keeps job state, dataset metadata or the ledger to itself, so any API can
  serve what another queued and any worker can finish what another started.

  SQLite (the default, no server needed):
    .\scripts\run_stack.ps1 -ApiPorts 5000,5001 -WorkerIds wA,wB
  MySQL / MariaDB (settings from src/cloud/run/init_mysql_store.py):
    .\scripts\run_stack.ps1 -DbBackend mysql -CredentialsFile data\mysql_credentials.env
#>
param(
    [string]$ApiPorts = '5000,5001',
    [string]$WorkerIds = 'wA,wB',
    [string]$DbPath = '',
    [ValidateSet('sqlite', 'mysql')]
    [string]$DbBackend = 'sqlite',
    [string]$CredentialsFile = '',
    [int]$LeaseSeconds = 900,
    [int]$Concurrency = 2,
    [string]$PythonPath = ''
)

# Comma separated strings rather than arrays: powershell -File passes the argument
# text as one string, so -ApiPorts 5000,5001 would otherwise arrive as "5000,5001".
$apiPortsList = @($ApiPorts -split ',' | Where-Object { $_.Trim() } | ForEach-Object { [int]$_.Trim() })
$workerList = @($WorkerIds -split ',' | Where-Object { $_.Trim() })

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$tmp = Join-Path $root 'output\tmp'
if (-not (Test-Path $tmp)) { New-Item -ItemType Directory -Path $tmp | Out-Null }

if (-not $PythonPath) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $pythonPath = $cmd.Source }
}
if (-not $pythonPath) {
    Write-Host "Python not found; activate the environment or pass -PythonPath" -ForegroundColor Red
    exit 1
}

# The backend has to be named even for SQLite: a credential file left on disk would
# otherwise make src/cloud/config.py select the server.
$store = @{ CEMIS_DB_BACKEND = $DbBackend }
if ($DbBackend -eq 'sqlite') {
    if ($DbPath) { $store['CEMIS_DB_SQLITE_PATH'] = $DbPath }
}
else {
    if ($CredentialsFile) { $store['CEMIS_DB_CREDENTIALS'] = $CredentialsFile }
}

function Start-Leg {
    param($argList, $log, $env)
    $saved = @{}
    foreach ($k in $env.Keys) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k)
        Set-Item -Path "env:$k" -Value $env[$k]
    }
    $p = Start-Process -FilePath $pythonPath -ArgumentList $argList -WorkingDirectory $root `
        -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$log.out" -RedirectStandardError "$log.err"
    foreach ($k in $env.Keys) {
        if ($null -eq $saved[$k]) { Remove-Item -Path "env:$k" -ErrorAction SilentlyContinue }
        else { Set-Item -Path "env:$k" -Value $saved[$k] }
    }
    return $p
}

$legs = @()
# an empty entry means "start no leg of this kind", which lets one more API or
# worker be added to a stack that is already running
foreach ($port in $apiPortsList) {
    $env = $store.Clone()
    $env['CEMIS_API_PORT'] = "$port"
    $legs += , @("api-$port", @('src\cloud\run\api_server.py'), $env)
}
foreach ($w in $workerList) {
    $legs += , @("worker-$w", @('src\cloud\run\calc_worker.py', '--worker-id', $w,
                                '--concurrency', "$Concurrency",
                                '--lease-seconds', "$LeaseSeconds"), $store.Clone())
}

Write-Output "store: $DbBackend $(if ($DbBackend -eq 'sqlite') { $DbPath } else { $CredentialsFile })"
$rows = @()
foreach ($leg in $legs) {
    $p = Start-Leg $leg[1] (Join-Path $tmp ('stack_' + $leg[0])) $leg[2]
    Write-Output "$($leg[0]) pid=$($p.Id)"
    $rows += [pscustomobject]@{ name = $leg[0]; pid = $p.Id }
}
$rows | ConvertTo-Json -Compress | Set-Content -Encoding ASCII (Join-Path $tmp 'stack_pids.json')
