<#
  Start the CEMIS web API (DaaS + CaaS + chaincode endpoints).

  No GDAL_DATA / PROJ_DATA / PYTHONPATH presets are required: api_server.py fixes
  sys.path itself and services/calc/sectors.py injects PYTHONPATH into every
  calculation subprocess.
#>
param(
    [int]$Port = 5000,
    [string]$PythonPath = ''
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not $PythonPath) {
    # whatever is active in this shell: an activated conda environment puts its
    # own python first on PATH, so nothing here hardcodes one developer's machine
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $pythonPath = $cmd.Source }
}
if (-not $pythonPath -or -not (Test-Path $pythonPath)) {
    Write-Host "Python not found. Create and activate the environment first, e.g." -ForegroundColor Red
    Write-Host "    conda env create -f environment.yml && conda activate cemis"
    Write-Host "or pass -PythonPath <full path to python.exe>"
    exit 1
}

$env:CEMIS_API_PORT = "$Port"
Write-Host "CEMIS API on http://127.0.0.1:$Port  (base dir: $PSScriptRoot)"
& $pythonPath src\cloud\run\api_server.py
