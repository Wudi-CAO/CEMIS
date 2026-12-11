<#
  Start one calculation worker: it claims queued jobs from the database and runs
  the sector commands as subprocesses.

  Several workers may run at once. Claims are one-row UPDATEs with a lease, so a
  job is never executed twice, and a worker that dies has its lease taken over by
  another one once CEMIS_JOB_LEASE_SECONDS expires.
#>
param(
    [string]$WorkerId = "w$PID",
    [int]$Concurrency = 2,
    [int]$LeaseSeconds = 900,
    [string[]]$Sectors = @(),
    [switch]$Drain,
    [string]$PythonPath = ''
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not $PythonPath) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $pythonPath = $cmd.Source }
}
if (-not $pythonPath -or -not (Test-Path $pythonPath)) {
    Write-Host "Python not found; activate the environment or pass -PythonPath" -ForegroundColor Red
    exit 1
}

$argList = @('src\cloud\run\calc_worker.py', '--worker-id', $WorkerId,
             '--concurrency', "$Concurrency", '--lease-seconds', "$LeaseSeconds")
if ($Sectors) { $argList += @('--sectors', ($Sectors -join ',')) }
if ($Drain) { $argList += '--drain' }

Write-Host "CEMIS worker $WorkerId (concurrency $Concurrency, sectors $(if ($Sectors) { $Sectors -join ',' } else { 'all' }))"
& $pythonPath @argList
