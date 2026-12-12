$ErrorActionPreference = "Stop"

$pidFile = Join-Path $env:TEMP "agentshield-dev-pids.json"
if (-not (Test-Path $pidFile)) {
  Write-Host "No PID file found at $pidFile. Nothing to stop."
  exit 0
}

$pids = Get-Content -Raw $pidFile | ConvertFrom-Json
foreach ($entry in @("frontend_pid", "gateway_pid", "backend_pid")) {
  $procId = $pids.$entry
  if ($procId) {
    try {
      & taskkill /PID $procId /T /F 2>$null | Out-Null
      Write-Host "Stopped $entry ($procId)"
    } catch {
      Write-Host "Process $entry ($procId) was already stopped."
    }
  }
}

Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
Write-Host "AgentShield dev stack stopped."
