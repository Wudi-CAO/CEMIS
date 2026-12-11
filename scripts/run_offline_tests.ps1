<#
  Run the regression suite that needs no running server.

  The live-stack scripts (sdk_test, stack_verify, stack_chaos, conn_leak_probe,
  test_caas_daas) are listed in the README and need scripts\run_stack.ps1 first,
  because their whole purpose is to talk to more than one process.
#>
param(
    [string]$PythonPath = '',
    [ValidateSet('sqlite', 'mysql')]
    [string]$Backend = 'sqlite'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

if (-not $PythonPath) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $pythonPath = $cmd.Source }
}
if (-not $pythonPath) {
    Write-Host "Python not found; activate the environment or pass -PythonPath" -ForegroundColor Red
    exit 1
}

$env:CEMIS_DB_BACKEND = $Backend
$env:CEMIS_TEST_BACKEND = $Backend
$failed = 0

if ($Backend -eq 'mysql') {
    Write-Host "expecting a reachable server; create the tables with" -ForegroundColor Yellow
    Write-Host "  python src/cloud/run/init_mysql_store.py --database <name> --user <user>" -ForegroundColor Yellow
}

foreach ($script in 'store_test.py', 'worker_test.py', 'api_job_test.py', 'api_daas_test.py') {
    Write-Host "`n=== $script ($Backend) ==="
    if ($Backend -eq 'sqlite') {
        # every suite gets its own file: a row left behind by one suite would
        # change what the next one, or the next run, finds in the queue
        $dbPath = Join-Path $root ('output\tmp\' + ($script -replace '\.py$', '') + '.db')
        New-Item -ItemType Directory -Path (Split-Path $dbPath) -Force | Out-Null
        Remove-Item ($dbPath + '*') -Force -ErrorAction SilentlyContinue
        $env:CEMIS_DB_SQLITE_PATH = $dbPath
    }
    & $pythonPath (Join-Path $root "tests\$script")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "$script FAILED" -ForegroundColor Red
        $failed++
    }
}

if ($failed) {
    Write-Host "`n$failed script(s) failed" -ForegroundColor Red
    exit 1
}
Write-Host "`nall offline suites passed"
