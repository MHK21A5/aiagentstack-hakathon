$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonExe = Join-Path $repoRoot ".venv\Scripts\python.exe"
$kubeconfigPath = Join-Path $repoRoot "infra\gateway.kubeconfig"
$frontendDir = Join-Path $repoRoot "frontend"
$fixturePath = Join-Path $repoRoot "fixtures\contract_create.json"
$pidFile = Join-Path $env:TEMP "agentshield-dev-pids.json"

if (-not (Test-Path $pythonExe)) {
  throw "Missing Python virtual environment at '$pythonExe'. Create .venv and install requirements.txt / requirements-dev.txt first."
}
if (-not (Test-Path $kubeconfigPath)) {
  throw "Missing '$kubeconfigPath'. Run .\infra\make-gateway-kubeconfig.ps1 first."
}
if (-not (Test-Path $fixturePath)) {
  throw "Missing fixture file '$fixturePath'."
}

$sharedSecret = "fake-dev-gateway-secret-change-me"
$adminUsername = "dev-admin"
$adminPassword = "dev-admin-password-change-me"

$backendCmd = @"
`$env:GATEWAY_SHARED_SECRET = '$sharedSecret'
`$env:GATEWAY_INTERNAL_URL = 'http://127.0.0.1:9001'
`$env:AGENTSHIELD_EXECUTOR = 'gateway'
`$env:GATEWAY_URL = 'http://127.0.0.1:9000/mcp'
`$env:AGENTSHIELD_ADMIN_USERNAME = '$adminUsername'
`$env:AGENTSHIELD_ADMIN_PASSWORD = '$adminPassword'
& '$pythonExe' -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"@

$backendProc = Start-Process -FilePath "pwsh" -ArgumentList @("-NoExit", "-Command", $backendCmd) -WorkingDirectory $repoRoot -PassThru

Write-Host "Waiting for backend health at http://127.0.0.1:8000/api/v1/health ..."
$healthy = $false
for ($i = 0; $i -lt 60; $i++) {
  try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health" -Method Get -TimeoutSec 2
    if ($health.status -eq "healthy") {
      $healthy = $true
      break
    }
  } catch {
    Start-Sleep -Milliseconds 500
  }
}
if (-not $healthy) {
  throw "Backend did not become healthy at http://127.0.0.1:8000/api/v1/health within 30s."
}

$loginBody = @{
  username = $adminUsername
  password = $adminPassword
} | ConvertTo-Json
$loginResp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/auth/login" -Method Post -ContentType "application/json" -Body $loginBody
$headers = @{
  Authorization = "Bearer $($loginResp.access_token)"
}

$contractPayload = Get-Content -Raw $fixturePath | ConvertFrom-Json
$contractPayload.action.namespace = "demo"
$contractPayload.action.target = "deployment/demo-app"
$contractJson = $contractPayload | ConvertTo-Json -Depth 10

$contract = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/contracts" -Method Post -Headers $headers -ContentType "application/json" -Body $contractJson
$contractId = $contract.contract_id

if ($contract.status -eq "PENDING_APPROVAL") {
  $approveBody = @{
    contract_id = $contractId
    contract_version = $contract.version
    digest = $contract.digest
    decision = "APPROVE"
  } | ConvertTo-Json
  Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/approvals" -Method Post -Headers $headers -ContentType "application/json" -Body $approveBody | Out-Null
}

$gatewayCmd = @"
Remove-Item Env:AGENTSHIELD_DEV_AUTHORITY -ErrorAction SilentlyContinue
`$env:GATEWAY_KUBECONFIG = '$kubeconfigPath'
`$env:GATEWAY_SHARED_SECRET = '$sharedSecret'
`$env:AGENTSHIELD_BACKEND_URL = 'http://127.0.0.1:8000'
`$env:AGENTSHIELD_CONTRACT_ID = '$contractId'
`$env:GATEWAY_HOST = '127.0.0.1'
`$env:GATEWAY_PORT = '9000'
`$env:GATEWAY_INTERNAL_HOST = '127.0.0.1'
`$env:GATEWAY_INTERNAL_PORT = '9001'
& '$pythonExe' -m gateway.runtime
"@

$gatewayProc = Start-Process -FilePath "pwsh" -ArgumentList @("-NoExit", "-Command", $gatewayCmd) -WorkingDirectory $repoRoot -PassThru

$frontendCmd = @"
`$env:VITE_API_URL = '/api'
corepack pnpm dev
"@

$frontendProc = Start-Process -FilePath "pwsh" -ArgumentList @("-NoExit", "-Command", $frontendCmd) -WorkingDirectory $frontendDir -PassThru

@{
  backend_pid = $backendProc.Id
  gateway_pid = $gatewayProc.Id
  frontend_pid = $frontendProc.Id
  contract_id = $contractId
} | ConvertTo-Json | Set-Content -Path $pidFile -Encoding UTF8

Write-Host ""
Write-Host "AgentShield dev stack started:"
Write-Host "  Frontend UI : http://localhost:5173"
Write-Host "  Backend API : http://127.0.0.1:8000/docs"
Write-Host "  Gateway MCP : http://127.0.0.1:9000/mcp"
Write-Host "  Contract ID : $contractId"
Write-Host "  Dev Login   : $adminUsername / $adminPassword (ADMIN)"
Write-Host "  Stop Stack  : .\infra\stop-dev.ps1"
