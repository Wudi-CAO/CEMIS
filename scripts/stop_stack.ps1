<#
  Stop the API servers and calculation workers started by run_stack.ps1.

  Only the two CEMIS entry points are matched, so unrelated Python processes and
  any editor or language server stay untouched.
#>
param([switch]$WhatIf)

$targets = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object { $_.CommandLine -match 'api_server\.py|calc_worker\.py' }

if (-not $targets) {
    Write-Output "no CEMIS api_server.py / calc_worker.py processes running"
    return
}

$targets | ForEach-Object {
    Write-Output "pid=$($_.ProcessId) $($_.CommandLine)"
    if ($WhatIf) { return }
    Stop-Process -Id $_.ProcessId -Force -ErrorAction Continue
}

if ($WhatIf) {
    Write-Output "$($targets.Count) process(es) would be stopped"
}
else {
    Write-Output "$($targets.Count) process(es) stopped"
}
